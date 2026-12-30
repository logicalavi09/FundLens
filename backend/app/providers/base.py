"""Provider-independent LLM abstraction.

Groq and OpenAI both expose an OpenAI-compatible chat-completions API, so the
HTTP plumbing lives in `OpenAICompatibleProvider`. Model names are always read
from settings (environment variables) – never hardcoded in source.
"""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, ClassVar

import httpx

from app.config import Settings, get_settings
from app.core.exceptions import AINotConfiguredError, AIProviderError
from app.core.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class LLMMessage:
    role: str  # system | user | assistant
    content: str

    def as_dict(self) -> dict[str, str]:
        return {"role": self.role, "content": self.content}


@dataclass
class AIResponse:
    text: str
    provider: str
    model: str
    latency_ms: int
    usage: dict[str, Any] | None = None
    finish_reason: str | None = None
    raw: dict[str, Any] | None = field(default=None, repr=False)


class BaseAIProvider(ABC):
    name: ClassVar[str] = "base"
    api_key_env: ClassVar[str] = "API_KEY"
    model_env: ClassVar[str] = "MODEL"

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        base_url: str,
        timeout: float = 30.0,
        max_tokens: int = 900,
        temperature: float = 0.2,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._api_key = (api_key or "").strip()
        self._model = (model or "").strip()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.temperature = temperature
        self._transport = transport

    @property
    def is_configured(self) -> bool:
        return bool(self._api_key and self._model)

    @property
    def model(self) -> str | None:
        return self._model or None

    @property
    def missing_config(self) -> list[str]:
        missing: list[str] = []
        if not self._api_key:
            missing.append(self.api_key_env)
        if not self._model:
            missing.append(self.model_env)
        return missing

    def require_configured(self) -> None:
        if not self.is_configured:
            raise AINotConfiguredError(
                f"AI provider '{self.name}' is not configured. Set {', '.join(self.missing_config)} in the backend environment. "
                "All other FundLens features continue to work without an AI provider.",
                details={"provider": self.name, "missing": self.missing_config},
            )

    @abstractmethod
    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> AIResponse:
        raise NotImplementedError

    def _raise_for_status(self, response: httpx.Response) -> None:
        status = response.status_code
        if status < 400:
            return
        body_text = response.text[:300]
        if status in (401, 403):
            raise AIProviderError(
                f"AI provider '{self.name}' rejected the credentials (HTTP {status}). Check {self.api_key_env}.",
                code="ai_auth_error",
                details={"provider": self.name, "status": status},
            )
        if status == 429:
            retry_after = response.headers.get("retry-after")
            raise AIProviderError(
                f"AI provider '{self.name}' rate-limited the request. Please retry shortly.",
                code="ai_rate_limited",
                details={"provider": self.name, "retry_after": retry_after},
            )
        if status == 404:
            raise AIProviderError(
                f"AI provider '{self.name}' returned 404 – check {self.model_env} (the configured model may not exist).",
                code="ai_model_not_found",
                details={"provider": self.name, "status": status},
            )
        if status >= 500:
            raise AIProviderError(
                f"AI provider '{self.name}' is temporarily unavailable (HTTP {status}).",
                code="ai_provider_unavailable",
                details={"provider": self.name, "status": status},
            )
        # Avoid echoing potentially sensitive request details.
        message = "AI provider request was rejected"
        try:
            error = response.json().get("error", {})
            if isinstance(error, dict) and error.get("message"):
                message = f"AI provider rejected the request: {str(error['message'])[:200]}"
        except Exception:  # noqa: BLE001
            logger.debug("provider error body was not JSON", extra={"extra_fields": {"body": body_text}})
        raise AIProviderError(message, code="ai_request_rejected", details={"provider": self.name, "status": status})

    async def _post_json(self, path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
        url = f"{self.base_url}{path}"
        headers = {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=self.timeout, transport=self._transport) as client:
                response = await client.post(url, json=payload, headers=headers)
        except httpx.TimeoutException as exc:
            raise AIProviderError(
                f"AI provider '{self.name}' timed out after {self.timeout:.0f}s.",
                code="ai_timeout",
                details={"provider": self.name},
            ) from exc
        except httpx.HTTPError as exc:
            raise AIProviderError(
                f"Could not reach AI provider '{self.name}'. Check network connectivity.",
                code="ai_network_error",
                details={"provider": self.name},
            ) from exc
        self._raise_for_status(response)
        latency_ms = int((time.perf_counter() - started) * 1000)
        try:
            return response.json(), latency_ms
        except ValueError as exc:
            raise AIProviderError(
                f"AI provider '{self.name}' returned a non-JSON response.",
                code="ai_invalid_response",
                details={"provider": self.name},
            ) from exc


class OpenAICompatibleProvider(BaseAIProvider):
    """Shared implementation for OpenAI-compatible `/chat/completions` endpoints."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)

    def _build_payload(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None,
        max_tokens: int | None,
        json_mode: bool = False,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": [m.as_dict() for m in messages],
            "temperature": self.temperature if temperature is None else temperature,
            "max_tokens": self.max_tokens if max_tokens is None else max_tokens,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        return payload

    async def generate(
        self,
        messages: list[LLMMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_mode: bool = False,
    ) -> AIResponse:
        self.require_configured()
        payload = self._build_payload(messages, temperature=temperature, max_tokens=max_tokens, json_mode=json_mode)
        data, latency_ms = await self._post_json("/chat/completions", payload)
        try:
            choice = data["choices"][0]
            text = (choice.get("message") or {}).get("content") or ""
            finish_reason = choice.get("finish_reason")
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderError(
                f"AI provider '{self.name}' returned an unexpected response shape.",
                code="ai_invalid_response",
                details={"provider": self.name},
            ) from exc
        if not isinstance(text, str) or not text.strip():
            raise AIProviderError(
                f"AI provider '{self.name}' returned an empty response.",
                code="ai_empty_response",
                details={"provider": self.name, "finish_reason": finish_reason},
            )
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else None
        return AIResponse(
            text=text.strip(),
            provider=self.name,
            model=str(data.get("model") or self._model),
            latency_ms=latency_ms,
            usage=usage,
            finish_reason=finish_reason,
        )


def _settings_provider_kwargs(settings: Settings) -> dict[str, Any]:
    return {
        "timeout": settings.ai_timeout_seconds,
        "max_tokens": settings.ai_max_tokens,
        "temperature": settings.ai_temperature,
    }


class GroqProvider(OpenAICompatibleProvider):
    name = "groq"
    api_key_env = "GROQ_API_KEY"
    model_env = "GROQ_MODEL"

    @classmethod
    def from_settings(cls, settings: Settings | None = None, **overrides: Any) -> "GroqProvider":
        settings = settings or get_settings()
        return cls(
            api_key=settings.groq_api_key,
            model=settings.groq_model,
            base_url=settings.groq_base_url,
            **_settings_provider_kwargs(settings),
            **overrides,
        )


class OpenAIProvider(OpenAICompatibleProvider):
    name = "openai"
    api_key_env = "OPENAI_API_KEY"
    model_env = "OPENAI_MODEL"

    @classmethod
    def from_settings(cls, settings: Settings | None = None, **overrides: Any) -> "OpenAIProvider":
        settings = settings or get_settings()
        return cls(
            api_key=settings.openai_api_key,
            model=settings.openai_model,
            base_url=settings.openai_base_url,
            **_settings_provider_kwargs(settings),
            **overrides,
        )


class MockProvider(BaseAIProvider):
    """Deterministic provider for unit tests and offline evaluation plumbing.

    Never selected by configuration; tests inject it explicitly.
    """

    name = "mock"
    api_key_env = "MOCK_API_KEY"
    model_env = "MOCK_MODEL"

    def __init__(self, responses: list[str] | None = None, responder=None, **_: Any) -> None:
        super().__init__(api_key="mock", model="mock-model", base_url="mock://local")
        self._responses = list(responses or [])
        self._responder = responder
        self.calls: list[list[LLMMessage]] = []

    async def generate(self, messages, *, temperature=None, max_tokens=None, json_mode=False) -> AIResponse:
        self.calls.append(list(messages))
        if self._responder is not None:
            result = self._responder(messages)
            if isinstance(result, Exception):
                raise result
            text = result
        elif self._responses:
            text = self._responses.pop(0)
        else:
            text = (
                "This is an educational explanation based only on the verified metrics provided. "
                "Past performance does not guarantee future results. This is not personalized investment advice."
            )
        return AIResponse(text=text, provider=self.name, model="mock-model", latency_ms=1, usage={"total_tokens": 0})
