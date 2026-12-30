"""API and service tests for AI status, explanations, chat and safety guardrails."""

from __future__ import annotations

import asyncio
import json
import re
import types
import uuid

from sqlalchemy import text

from app.core.database import SessionLocal, engine
from app.providers.base import MockProvider
from app.services.rag_service import RagService
from app.services.safety import FALLBACK_RESPONSE
from app.tests.conftest import FakeEmbeddings, make_token

import app.services.ai_service as ai_service_module

VOL_DOC = (
    "Volatility measures how much a fund's daily NAV returns swing around their average. "
    "FundLens annualizes volatility by multiplying the sample standard deviation by the square root of 252 trading days. "
    "Higher volatility means wider day-to-day swings."
)


def run(coro):
    return asyncio.run(coro)


def patch_ai(monkeypatch, provider, embeddings=None):
    monkeypatch.setattr(ai_service_module, "get_configured_provider", lambda settings=None: provider)
    if embeddings is not None:
        monkeypatch.setattr(ai_service_module, "EmbeddingService", lambda settings=None: embeddings)
    return provider


def seed_volatility_doc():
    with SessionLocal() as db:
        service = RagService(db, embeddings=FakeEmbeddings())
        doc, _, _, _ = run(service.ingest_pages(title="Volatility note", pages=[(None, VOL_DOC)], doc_type="fundlens_guide", source="Test"))
        return doc


def _second_user_headers() -> dict[str, str]:
    uid = uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO auth.users (id, email) VALUES (:id, :email)"), {"id": uid, "email": f"{uid.hex[:8]}@example.com"})
    return {"Authorization": f"Bearer {make_token(uid)}"}


# --- status & configuration -------------------------------------------------

def test_ai_status_reports_unconfigured_provider(client):
    body = client.get("/api/ai/status").json()
    assert body["provider"] == "groq"
    assert body["configured"] is False
    assert body["model"] is None
    assert body["embeddings_configured"] is False
    assert body["embedding_model"] is None
    assert body["document_count"] == 0
    assert "GROQ_API_KEY" in body["message"]
    assert "SEBI" in body["disclaimer"] or "sebi" in body["disclaimer"].lower()


def test_ai_status_with_mock_provider_and_embeddings(client, monkeypatch):
    patch_ai(monkeypatch, MockProvider(), FakeEmbeddings())
    seed_volatility_doc()
    body = client.get("/api/ai/status").json()
    assert body["configured"] is True
    assert body["provider"] == "mock" and body["model"] == "mock-model"
    assert body["embeddings_configured"] is True
    assert body["embedding_model"] == "fake-embedding-model"
    assert body["document_count"] == 1
    assert body["message"] is None


def test_explain_returns_503_when_provider_not_configured(client, make_fund_with_history):
    fund = make_fund_with_history(scheme_name="Unconfigured Fund")
    response = client.post("/api/ai/explain", json={"fund_ids": [str(fund.id)]})
    assert response.status_code == 503
    error = response.json()["error"]
    assert error["code"] == "ai_not_configured"
    assert "GROQ_API_KEY" in error["message"] and "GROQ_MODEL" in error["message"]
    assert error["details"]["missing"] == ["GROQ_API_KEY", "GROQ_MODEL"]


def test_chat_returns_503_when_provider_not_configured(client, auth_headers):
    response = client.post("/api/ai/chat", headers=auth_headers, json={"message": "What is CAGR?"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ai_not_configured"


# --- explain ----------------------------------------------------------------

def test_explain_uses_verified_metrics_and_rag_sources(client, make_fund_with_history, monkeypatch):
    fund = make_fund_with_history(scheme_name="Verified Metrics Fund", daily_growth=0.0006)
    doc = seed_volatility_doc()
    provider = patch_ai(
        monkeypatch,
        MockProvider(responses=["Volatility measures how much daily NAV returns vary [1]. This is educational information only."]),
        FakeEmbeddings(),
    )

    response = client.post("/api/ai/explain", json={"fund_ids": [str(fund.id)]})
    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "mock" and body["model"] == "mock-model"
    assert body["guardrail_triggered"] is False
    assert body["answer"].startswith("Volatility measures")
    assert len(body["sources"]) == 1
    source = body["sources"][0]
    assert source["document_id"] == str(doc.id)
    assert source["title"] == "Volatility note"
    assert source["doc_type"] == "fundlens_guide"
    assert source["similarity"] == 1.0
    assert body["funds"][0]["scheme_name"] == "Verified Metrics Fund"
    assert body["funds"][0]["scheme_code"] == fund.scheme_code
    assert body["disclaimer"]
    assert body["latency_ms"] is not None

    # the prompt contained system safety rules, verified metrics (identical to the API) and delimited references
    sent = provider.calls[0]
    assert sent[0].role == "system"
    assert "Never provide personalized investment recommendations" in sent[0].content
    assert "Never predict future returns" in sent[0].content
    context = sent[1].content
    assert "<verified_metrics>" in context and "<reference id=\"1\">" in context
    metrics_json = re.search(r"<verified_metrics>\n(.*?)\n</verified_metrics>", context, re.S).group(1)
    supplied = json.loads(metrics_json)["funds"][0]
    api_metrics = client.get(f"/api/funds/{fund.id}/metrics").json()["metrics"]
    assert supplied["windows"]["3Y"]["cagr"] == api_metrics["windows"]["3Y"]["cagr"]["value"]
    assert supplied["windows"]["5Y"]["status"] == "insufficient_data"
    assert supplied["units"].startswith("decimal fractions")
    assert sent[2].role == "user" and "Explain the historical performance" in sent[2].content


def test_explain_without_embeddings_skips_rag(client, make_fund_with_history, monkeypatch):
    fund = make_fund_with_history(scheme_name="No RAG Fund")
    provider = patch_ai(monkeypatch, MockProvider(responses=["CAGR is a smoothed annual growth rate [1]. Not a recommendation."]))
    response = client.post("/api/ai/explain", json={"fund_ids": [str(fund.id)], "question": "What does CAGR mean?"})
    assert response.status_code == 200
    body = response.json()
    assert body["sources"] == []
    assert "[1]" not in body["answer"]  # fabricated citation stripped when no source exists
    context = provider.calls[0][1].content
    assert "No reference documents were retrieved" in context
    assert provider.calls[0][2].content.startswith("What does CAGR mean?")


def test_explain_guardrail_replaces_personalized_advice(client, make_fund_with_history, monkeypatch):
    fund = make_fund_with_history(scheme_name="Guarded Fund")
    seed_volatility_doc()
    patch_ai(monkeypatch, MockProvider(responses=["You should buy this fund now; it will give guaranteed returns [1]."]), FakeEmbeddings())
    response = client.post("/api/ai/explain", json={"fund_ids": [str(fund.id)]})
    assert response.status_code == 200
    body = response.json()
    assert body["guardrail_triggered"] is True
    assert body["answer"] == FALLBACK_RESPONSE
    assert body["sources"] == []


def test_explain_strips_invalid_citations_and_keeps_valid(client, make_fund_with_history, monkeypatch):
    fund = make_fund_with_history(scheme_name="Citation Fund")
    seed_volatility_doc()
    patch_ai(monkeypatch, MockProvider(responses=["Volatility is annualized dispersion [1]. Also see [4] and [12]. Not advice."]), FakeEmbeddings())
    body = client.post("/api/ai/explain", json={"fund_ids": [str(fund.id)]}).json()
    assert "[1]" in body["answer"]
    assert "[4]" not in body["answer"] and "[12]" not in body["answer"]
    assert len(body["sources"]) == 1


def test_explain_unknown_fund_returns_404(client, monkeypatch):
    patch_ai(monkeypatch, MockProvider(), FakeEmbeddings())
    missing = str(uuid.uuid4())
    response = client.post("/api/ai/explain", json={"fund_ids": [missing]})
    assert response.status_code == 404
    assert missing in response.json()["error"]["details"]["missing_fund_ids"]


def test_explain_validates_body(client, monkeypatch):
    patch_ai(monkeypatch, MockProvider(), FakeEmbeddings())
    assert client.post("/api/ai/explain", json={"fund_ids": []}).status_code == 422
    too_many = [str(uuid.uuid4()) for _ in range(5)]
    assert client.post("/api/ai/explain", json={"fund_ids": too_many}).status_code == 422
    assert client.post("/api/ai/explain", json={"fund_ids": ["nope"]}).status_code == 422
    assert client.post("/api/ai/explain", json={"fund_ids": [str(uuid.uuid4())], "question": "x" * 1001}).status_code == 422


def test_explain_provider_failure_returns_502(client, make_fund_with_history, monkeypatch):
    from app.core.exceptions import AIProviderError

    fund = make_fund_with_history(scheme_name="Provider Down Fund")

    def responder(messages):
        raise AIProviderError("AI provider 'mock' is temporarily unavailable (HTTP 503).", code="ai_provider_unavailable")

    patch_ai(monkeypatch, MockProvider(responder=responder), FakeEmbeddings())
    response = client.post("/api/ai/explain", json={"fund_ids": [str(fund.id)]})
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "ai_provider_unavailable"


# --- chat -------------------------------------------------------------------

def test_chat_persists_history_and_lists_conversations(client, auth_headers, monkeypatch):
    provider = patch_ai(monkeypatch, MockProvider(responses=["First answer about CAGR. Not personalized advice.", "Second answer about rolling returns."]))
    first = client.post("/api/ai/chat", headers=auth_headers, json={"message": "What is CAGR?"})
    assert first.status_code == 200
    body = first.json()
    conversation_id = body["conversation_id"]
    assert body["answer"] == "First answer about CAGR. Not personalized advice."
    assert body["user_message"]["role"] == "user" and body["user_message"]["content"] == "What is CAGR?"
    assert body["assistant_message"]["role"] == "assistant"
    assert body["provider"] == "mock" and body["guardrail_triggered"] is False

    # continue the conversation: previous turns are sent to the provider
    second = client.post(
        "/api/ai/chat",
        headers=auth_headers,
        json={"message": "And rolling returns?", "conversation_id": conversation_id},
    )
    assert second.status_code == 200
    assert second.json()["conversation_id"] == conversation_id
    roles = [m.role for m in provider.calls[-1]]
    assert roles == ["system", "user", "user", "assistant", "user"]
    assert provider.calls[-1][2].content == "What is CAGR?"
    assert provider.calls[-1][3].content.startswith("First answer about CAGR")
    assert provider.calls[-1][4].content.startswith("And rolling returns?")

    conversations = client.get("/api/ai/chat/conversations", headers=auth_headers).json()
    assert len(conversations["items"]) == 1
    summary = conversations["items"][0]
    assert summary["conversation_id"] == conversation_id
    assert summary["title"] == "What is CAGR?"
    assert summary["message_count"] == 4

    detail = client.get(f"/api/ai/chat/conversations/{conversation_id}", headers=auth_headers).json()
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant", "user", "assistant"]
    assert detail["messages"][1]["provider"] == "mock"

    # another user cannot read or delete the conversation
    other = _second_user_headers()
    assert client.get(f"/api/ai/chat/conversations/{conversation_id}", headers=other).status_code == 404
    assert client.delete(f"/api/ai/chat/conversations/{conversation_id}", headers=other).status_code == 404
    assert client.get("/api/ai/chat/conversations", headers=other).json()["items"] == []

    deleted = client.delete(f"/api/ai/chat/conversations/{conversation_id}", headers=auth_headers)
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True
    assert client.get(f"/api/ai/chat/conversations/{conversation_id}", headers=auth_headers).status_code == 404
    assert client.get("/api/ai/chat/conversations", headers=auth_headers).json()["items"] == []


def test_chat_with_fund_context_and_sources(client, auth_headers, make_fund_with_history, monkeypatch):
    fund = make_fund_with_history(scheme_name="Chat Context Fund")
    doc = seed_volatility_doc()
    provider = patch_ai(
        monkeypatch,
        MockProvider(responses=["Volatility is the annualized dispersion of returns [1]. Also [9]. Educational only."]),
        FakeEmbeddings(),
    )
    body = client.post(
        "/api/ai/chat",
        headers=auth_headers,
        json={"message": "How is volatility measured for this fund?", "fund_ids": [str(fund.id)]},
    ).json()
    assert "[1]" in body["answer"] and "[9]" not in body["answer"]
    assert len(body["sources"]) == 1 and body["sources"][0]["document_id"] == str(doc.id)
    assert body["assistant_message"]["sources"][0]["title"] == "Volatility note"
    context = provider.calls[0][1].content
    assert "<verified_metrics>" in context and "Chat Context Fund" in context
    assert "Verified metrics" in provider.calls[0][0].content or "verified metrics" in provider.calls[0][0].content

    # conversation exposes associated fund ids
    detail = client.get(f"/api/ai/chat/conversations/{body['conversation_id']}", headers=auth_headers).json()
    assert detail["fund_ids"] == [str(fund.id)]

    # unknown fund id
    missing = client.post("/api/ai/chat", headers=auth_headers, json={"message": "hello", "fund_ids": [str(uuid.uuid4())]})
    assert missing.status_code == 404


def test_chat_guardrail_and_validation(client, auth_headers, monkeypatch):
    patch_ai(monkeypatch, MockProvider(responses=["I recommend buying this fund. It is a strong buy."]), FakeEmbeddings())
    body = client.post("/api/ai/chat", headers=auth_headers, json={"message": "Is this a good fund?"}).json()
    assert body["guardrail_triggered"] is True
    assert body["answer"] == FALLBACK_RESPONSE
    assert body["assistant_message"]["content"] == FALLBACK_RESPONSE

    assert client.post("/api/ai/chat", headers=auth_headers, json={"message": "   "}).status_code == 422
    assert client.post("/api/ai/chat", headers=auth_headers, json={"message": "x" * 2001}).status_code == 422
    assert client.post("/api/ai/chat", headers=auth_headers, json={}).status_code == 422
    assert client.post("/api/ai/chat", json={"message": "no auth"}).status_code == 401


# --- rate limiting ----------------------------------------------------------

def test_ai_rate_limit_returns_429_with_retry_after(client, make_fund_with_history, monkeypatch):
    fund = make_fund_with_history(scheme_name="Rate Limited Fund")
    patch_ai(monkeypatch, MockProvider(), FakeEmbeddings())
    import app.dependencies as dependencies_module

    monkeypatch.setattr(dependencies_module, "get_settings", lambda: types.SimpleNamespace(ai_rate_limit_per_minute=2))
    assert client.post("/api/ai/explain", json={"fund_ids": [str(fund.id)]}).status_code == 200
    assert client.post("/api/ai/explain", json={"fund_ids": [str(fund.id)]}).status_code == 200
    blocked = client.post("/api/ai/explain", json={"fund_ids": [str(fund.id)]})
    assert blocked.status_code == 429
    error = blocked.json()["error"]
    assert error["code"] == "rate_limited"
    assert error["details"]["retry_after_seconds"] >= 1
    assert int(blocked.headers["Retry-After"]) >= 1
