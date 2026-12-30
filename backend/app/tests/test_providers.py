"""Unit tests for AI providers and the embedding service (no real network)."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from app.config import Settings
from app.core.exceptions import AINotConfiguredError, AIProviderError, EmbeddingNotConfiguredError
from app.providers.base import AIResponse, GroqProvider, LLMMessage, MockProvider, OpenAIProvider
from app.providers.registry import available_providers, build_provider, get_configured_provider
from app.services.embedding_service import EmbeddingService


def run(coro):
    return asyncio.run(coro)


def _settings(**overrides) -> Settings:
    base = dict(
        environment="test",
        ai_provider="groq",
        groq_api_key="gsk-test",
        groq_model="test-groq-model",
        groq_base_url="https://api.groq.com/openai/v1",
        openai_api_key="sk-test",
        openai_model="test-openai-model",
        openai_base_url="https://api.openai.com/v1",
        openai_embedding_model="text-embedding-3-small",
        openai_embedding_dimensions=1536,
        database_url="postgresql+psycopg://localhost:5433/fundlens_test",
    )
    base.update(overrides)
    return Settings(**base)


def test_registry_lists_supported_providers() -> None:
    assert available_providers() == ["groq", "openai"]


def test_build_provider_returns_configured_provider() -> None:
    groq = build_provider("groq", _settings())
    assert isinstance(groq, GroqProvider) and groq.is_configured and groq.model == "test-groq-model"
    openai = build_provider("OpenAI", _settings())
    assert isinstance(openai, OpenAIProvider) and openai.model == "test-openai-model"


def test_build_provider_rejects_unknown() -> None:
    with pytest.raises(AINotConfiguredError) as exc:
        build_provider("anthropic", _settings())
    assert exc.value.status_code == 503
    assert exc.value.code == "ai_not_configured"


def test_missing_key_or_model_reports_missing_config() -> None:
    provider = GroqProvider.from_settings(_settings(groq_api_key="", groq_model=""))
    assert provider.is_configured is False
    assert provider.missing_config == ["GROQ_API_KEY", "GROQ_MODEL"]
    assert provider.model is None
    with pytest.raises(AINotConfiguredError) as exc:
        provider.require_configured()
    assert "GROQ_API_KEY, GROQ_MODEL" in exc.value.message
    with pytest.raises(AINotConfiguredError):
        run(provider.generate([LLMMessage("user", "hi")]))


def test_get_configured_provider_uses_default_provider() -> None:
    provider = get_configured_provider(_settings(ai_provider="openai", openai_model=""))
    assert isinstance(provider, OpenAIProvider)
    assert provider.is_configured is False


def _mock_provider(handler, **overrides) -> GroqProvider:
    settings = _settings(**overrides)
    return GroqProvider.from_settings(settings, transport=httpx.MockTransport(handler))


def _chat_completion(content: str = "Educational answer [1].") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "chatcmpl-test",
            "model": "test-groq-model",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        },
    )


def test_generate_success_parses_response_and_sends_expected_payload() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["body"] = json.loads(request.content)
        return _chat_completion("CAGR is the smoothed annual growth rate [1].")

    provider = _mock_provider(handler)
    response = run(provider.generate([LLMMessage("system", "be safe"), LLMMessage("user", "explain CAGR")], temperature=0.1, max_tokens=250, json_mode=True))
    assert isinstance(response, AIResponse)
    assert response.text == "CAGR is the smoothed annual growth rate [1]."
    assert response.provider == "groq" and response.model == "test-groq-model"
    assert response.usage == {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
    assert response.finish_reason == "stop" and response.latency_ms >= 0
    assert captured["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert captured["auth"] == "Bearer gsk-test"
    body = captured["body"]
    assert body["model"] == "test-groq-model"
    assert body["temperature"] == 0.1 and body["max_tokens"] == 250
    assert body["response_format"] == {"type": "json_object"}
    assert body["messages"] == [{"role": "system", "content": "be safe"}, {"role": "user", "content": "explain CAGR"}]


@pytest.mark.parametrize(
    "status,expected_code,expected_message_part",
    [
        (401, "ai_auth_error", "credentials"),
        (429, "ai_rate_limited", "rate-limited"),
        (404, "ai_model_not_found", "model"),
        (500, "ai_provider_unavailable", "unavailable"),
        (503, "ai_provider_unavailable", "unavailable"),
    ],
)
def test_generate_maps_http_errors(status: int, expected_code: str, expected_message_part: str) -> None:
    provider = _mock_provider(lambda request: httpx.Response(status, json={"error": {"message": "detail"}}))
    with pytest.raises(AIProviderError) as exc:
        run(provider.generate([LLMMessage("user", "hi")]))
    assert exc.value.code == expected_code
    assert expected_message_part in exc.value.message
    assert "gsk-test" not in exc.value.message


def test_generate_network_error_and_timeout() -> None:
    def timeout_handler(request):
        raise httpx.ReadTimeout("timed out", request=request)

    def connect_handler(request):
        raise httpx.ConnectError("no route", request=request)

    with pytest.raises(AIProviderError) as exc:
        run(_mock_provider(timeout_handler).generate([LLMMessage("user", "hi")]))
    assert exc.value.code == "ai_timeout"

    with pytest.raises(AIProviderError) as exc:
        run(_mock_provider(connect_handler).generate([LLMMessage("user", "hi")]))
    assert exc.value.code == "ai_network_error"


def test_generate_invalid_json_and_empty_content() -> None:
    with pytest.raises(AIProviderError) as exc:
        run(_mock_provider(lambda request: httpx.Response(200, text="<html>not json</html>")).generate([LLMMessage("user", "hi")]))
    assert exc.value.code == "ai_invalid_response"

    with pytest.raises(AIProviderError) as exc:
        run(_mock_provider(lambda request: _chat_completion("   ")).generate([LLMMessage("user", "hi")]))
    assert exc.value.code == "ai_empty_response"


def test_mock_provider_returns_scripted_responses() -> None:
    provider = MockProvider(responses=["first", "second"])
    first = run(provider.generate([LLMMessage("user", "a")]))
    second = run(provider.generate([LLMMessage("user", "b")]))
    third = run(provider.generate([LLMMessage("user", "c")]))
    assert first.text == "first" and second.text == "second"
    assert "not personalized investment advice" in third.text
    assert len(provider.calls) == 3


# --- embeddings -------------------------------------------------------------

def test_embedding_not_configured_raises() -> None:
    service = EmbeddingService(settings=_settings(openai_api_key=""))
    assert service.is_configured is False
    with pytest.raises(EmbeddingNotConfiguredError) as exc:
        run(service.embed(["hello"]))
    assert exc.value.status_code == 503 and exc.value.code == "embeddings_not_configured"


def test_embedding_calls_openai_and_validates_dimensions() -> None:
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content)
        batch = captured["body"]["input"]
        return httpx.Response(200, json={"data": [{"index": i, "embedding": [0.1] * 1536} for i in range(len(batch))]})

    service = EmbeddingService(settings=_settings(openai_embedding_dimensions=1536), transport=httpx.MockTransport(handler))
    vectors = run(service.embed(["first text", "second text"]))
    assert len(vectors) == 2 and len(vectors[0]) == 1536
    assert captured["url"] == "https://api.openai.com/v1/embeddings"
    assert captured["body"]["model"] == "text-embedding-3-small"
    assert captured["body"]["input"] == ["first text", "second text"]
    assert captured["body"]["dimensions"] == 1536


def test_embedding_dimension_mismatch_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [0.1] * 10}]})

    service = EmbeddingService(settings=_settings(openai_embedding_dimensions=1536), transport=httpx.MockTransport(handler))
    with pytest.raises(AIProviderError) as exc:
        run(service.embed(["text"]))
    assert exc.value.code == "embedding_dimension_mismatch"


def test_embedding_http_errors_are_mapped() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": {"message": "bad key"}})

    service = EmbeddingService(settings=_settings(), transport=httpx.MockTransport(handler))
    with pytest.raises(AIProviderError) as exc:
        run(service.embed(["text"]))
    assert exc.value.code == "embedding_provider_error"
    assert "OPENAI_API_KEY" in exc.value.message


def test_embedding_empty_input_returns_empty() -> None:
    service = EmbeddingService(settings=_settings())
    assert run(service.embed([])) == []
