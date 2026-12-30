"""Embedding service for RAG (OpenAI embeddings API or injected function)."""

from __future__ import annotations

from typing import Awaitable, Callable

import httpx

from app.config import Settings, get_settings
from app.core.exceptions import AIProviderError, EmbeddingNotConfiguredError
from app.core.logging import get_logger

logger = get_logger(__name__)

EmbedFn = Callable[[list[str]], Awaitable[list[list[float]]]]

_BATCH_SIZE = 64


class EmbeddingService:
    """Produces vectors for document chunks and search queries.

    If `OPENAI_API_KEY` is absent (and no embed function is injected) the
    service reports `is_configured == False`; documents can still be stored and
    embedded later via the admin `embed-pending` action.
    """

    api_key_env = "OPENAI_API_KEY"

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        embed_fn: EmbedFn | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings or get_settings()
        self._embed_fn = embed_fn
        self._transport = transport

    @property
    def model(self) -> str:
        return self.settings.openai_embedding_model

    @property
    def dimensions(self) -> int:
        return self.settings.openai_embedding_dimensions

    @property
    def is_configured(self) -> bool:
        if self._embed_fn is not None:
            return True
        return bool(self.settings.openai_api_key.strip() and self.settings.openai_embedding_model.strip())

    def require_configured(self) -> None:
        if not self.is_configured:
            raise EmbeddingNotConfiguredError(
                "Embeddings are not configured. Set OPENAI_API_KEY in the backend environment to enable "
                "semantic document search and retrieval-augmented answers. Documents can still be uploaded and "
                "will be embedded once a key is configured (POST /api/rag/embed-pending).",
                details={"provider": "openai", "missing": [self.api_key_env]},
            )

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.require_configured()
        cleaned = [(t or "").strip() for t in texts]
        if not cleaned:
            return []
        if self._embed_fn is not None:
            vectors = await self._embed_fn(cleaned)
        else:
            vectors = []
            for start in range(0, len(cleaned), _BATCH_SIZE):
                batch = cleaned[start:start + _BATCH_SIZE]
                vectors.extend(await self._call_openai(batch))
        if len(vectors) != len(cleaned):
            raise AIProviderError(
                "Embedding provider returned an unexpected number of vectors.",
                code="embedding_invalid_response",
            )
        for vector in vectors:
            if len(vector) != self.dimensions:
                raise AIProviderError(
                    f"Embedding dimension mismatch: expected {self.dimensions}, got {len(vector)}. "
                    "Check OPENAI_EMBEDDING_MODEL / OPENAI_EMBEDDING_DIMENSIONS.",
                    code="embedding_dimension_mismatch",
                )
        return vectors

    async def _call_openai(self, batch: list[str]) -> list[list[float]]:
        url = f"{self.settings.openai_base_url.rstrip('/')}/embeddings"
        headers = {"Authorization": f"Bearer {self.settings.openai_api_key.strip()}", "Content-Type": "application/json"}
        payload = {"model": self.model, "input": batch, "dimensions": self.dimensions}
        try:
            async with httpx.AsyncClient(timeout=self.settings.ai_timeout_seconds, transport=self._transport) as client:
                response = await client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise AIProviderError("Embedding provider timed out.", code="embedding_timeout") from exc
        except httpx.HTTPError as exc:
            raise AIProviderError("Could not reach the embedding provider.", code="embedding_network_error") from exc
        if response.status_code >= 400:
            message = "Embedding provider rejected the request."
            if response.status_code in (401, 403):
                message = "Embedding provider rejected the credentials. Check OPENAI_API_KEY."
            elif response.status_code == 429:
                message = "Embedding provider rate-limited the request. Retry shortly."
            elif response.status_code >= 500:
                message = "Embedding provider is temporarily unavailable."
            raise AIProviderError(message, code="embedding_provider_error", details={"status": response.status_code})
        try:
            items = response.json()["data"]
            return [list(item["embedding"]) for item in sorted(items, key=lambda item: item.get("index", 0))]
        except (KeyError, TypeError, ValueError) as exc:
            raise AIProviderError("Embedding provider returned an unexpected response.", code="embedding_invalid_response") from exc


def get_embedding_service(settings: Settings | None = None) -> EmbeddingService:
    return EmbeddingService(settings=settings)
