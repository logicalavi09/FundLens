"""Unit and API tests for RAG text processing, ingestion and retrieval."""

from __future__ import annotations

import asyncio
import io
import uuid

import pytest
from pypdf import PdfWriter

from app.core.database import SessionLocal
from app.core.exceptions import AIProviderError, ValidationError
from app.data_pipeline.knowledge_seed import SEED_DOCUMENTS
from app.services.rag_service import (
    RagService,
    chunk_text,
    clean_text,
    content_hash,
    parse_upload,
)
from app.tests.conftest import FakeEmbeddings


def run(coro):
    return asyncio.run(coro)


# --- text processing --------------------------------------------------------

def test_clean_text_normalises_whitespace_and_control_chars() -> None:
    raw = "  Hello\u00a0world  \r\n\r\n\r\nLine\x00two\t\twith   spaces  \x07 "
    cleaned = clean_text(raw)
    assert cleaned == "Hello world\n\nLine two with spaces"


def test_chunk_text_short_text_returns_single_chunk() -> None:
    assert chunk_text("Short note about NAV.", chunk_size=1000, overlap=150) == ["Short note about NAV."]
    assert chunk_text("   ", chunk_size=1000) == []


def test_chunk_text_splits_long_text_with_overlap() -> None:
    words = [f"word{i}" for i in range(600)]
    text = " ".join(words)
    chunks = chunk_text(text, chunk_size=400, overlap=100)
    assert len(chunks) > 3
    for chunk in chunks:
        assert chunk.strip()
        assert len(chunk) < 430
    # consecutive chunks share trailing / leading words (overlap)
    first_words = chunks[0].split()
    second_words = chunks[1].split()
    assert set(first_words[-10:]) & set(second_words[:15])
    # reconstructing covers the whole document
    assert all(word in " ".join(chunks) for word in ("word0", "word599"))


def test_chunk_text_handles_very_long_single_word() -> None:
    chunks = chunk_text("x" * 2500, chunk_size=1000, overlap=100)
    assert len(chunks) >= 1 and all(len(c) <= 1000 for c in chunks)


def test_parse_upload_text_and_markdown() -> None:
    parsed = parse_upload("note.txt", b"Line one\r\nLine two")
    assert parsed.pages == [(None, "Line one\nLine two")]
    assert parsed.page_count is None
    parsed_md = parse_upload("note.md", b"# Heading\n\nBody text")
    assert parsed_md.pages[0][1].startswith("# Heading")
    assert parse_upload(None, b"plain content").pages[0][1] == "plain content"


def test_parse_upload_pdf_without_text_is_rejected() -> None:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    with pytest.raises(ValidationError) as exc:
        parse_upload("scanned.pdf", buffer.getvalue())
    assert "No extractable text" in exc.value.message
    assert exc.value.status_code == 422


def test_parse_upload_rejects_unsupported_empty_and_corrupt_files() -> None:
    with pytest.raises(ValidationError):
        parse_upload("virus.exe", b"MZ binary")
    with pytest.raises(ValidationError):
        parse_upload("empty.txt", b"   \n\n ")
    with pytest.raises(ValidationError):
        parse_upload("empty.pdf", b"")
    with pytest.raises(ValidationError):
        parse_upload("broken.pdf", b"%PDF-1.4 not really a pdf")
    with pytest.raises(ValidationError):
        parse_upload("note.txt", b"\x00\x01\x02\x03")  # only control characters


def test_content_hash_ignores_whitespace_differences() -> None:
    a = content_hash([(None, "Hello   world\n\nThis  is a note.")])
    b = content_hash([(None, "Hello world\nThis is a note.")])
    assert a == b
    c = content_hash([(None, "Different content")])
    assert c != a


# --- service-level ingestion & search ---------------------------------------

_VOL_DOC = (
    "Volatility measures how much a fund's daily NAV returns swing around their average. "
    "FundLens annualizes volatility by multiplying the sample standard deviation by the square root of 252 trading days. "
    "Higher volatility means wider day-to-day swings. Volatility treats upside and downside moves equally."
)
_DD_DOC = (
    "Maximum drawdown measures the worst peak-to-trough decline in NAV over a period. "
    "For each observation the running peak is the highest NAV seen so far and the drawdown is NAV divided by the running peak minus one. "
    "A maximum drawdown of -0.25 means a 25 percent fall from the peak."
)


def test_ingest_pages_dedupe_embed_and_search():
    embeddings = FakeEmbeddings()
    with SessionLocal() as db:
        service = RagService(db, embeddings=embeddings)
        doc_vol, created, chunks, embedded = run(
            service.ingest_pages(title="Volatility note", pages=[(None, _VOL_DOC)], doc_type="fundlens_guide", source="Test")
        )
        assert created is True and chunks == 1 and embedded == 1
        assert doc_vol.content_hash and doc_vol.chunk_count == 1

        # identical content is deduplicated by content hash
        dup, created_again, chunks_again, embedded_again = run(
            service.ingest_pages(title="Volatility note copy", pages=[(None, _VOL_DOC + "  ")], doc_type="fundlens_guide")
        )
        assert created_again is False and dup.id == doc_vol.id and chunks_again == 0 and embedded_again == 0

        doc_dd, _, _, _ = run(service.ingest_pages(title="Drawdown note", pages=[(None, _DD_DOC)], doc_type="fundlens_guide"))
        assert len(service.list_documents()) == 2 and service.count_documents() == 2

        hits = run(service.semantic_search("how is volatility measured?", top_k=4))
        assert len(hits) >= 1
        assert hits[0].document_id == doc_vol.id
        assert hits[0].title == "Volatility note"
        assert hits[0].similarity == pytest.approx(1.0, abs=1e-3)
        assert all("volatility" in hit.content.lower() for hit in hits)

        dd_hits = run(service.semantic_search("explain drawdown", top_k=4))
        assert dd_hits[0].document_id == doc_dd.id

        # unrelated query does not match anything above the similarity threshold
        assert run(service.semantic_search("expense ratio", top_k=4)) == []

        # inactive documents are excluded from search
        from sqlalchemy import update
        from app.models.comparison import KnowledgeDocument

        db.execute(update(KnowledgeDocument).where(KnowledgeDocument.id == doc_vol.id).values(is_active=False))
        db.commit()
        assert all(hit.document_id != doc_vol.id for hit in run(service.semantic_search("volatility", top_k=4)))
        assert service.count_documents() == 2

        # delete cascades chunks
        service.delete_document(doc_vol.id)
        assert [d.id for d in service.list_documents()] == [doc_dd.id]
        assert service.embeddings.calls, "embedding function should have been called"


def test_ingest_without_embeddings_then_embed_pending():
    with SessionLocal() as db:
        real = RagService(db)
        assert real.embeddings.is_configured is False
        doc, created, chunks, embedded = run(
            real.ingest_pages(title="Volatility note", pages=[(None, _VOL_DOC)], doc_type="uploaded_text")
        )
        assert created and chunks == 1 and embedded == 0
        with pytest.raises(Exception):
            run(real.embed_pending())

        fake = RagService(db, embeddings=FakeEmbeddings())
        result = run(fake.embed_pending())
        assert result == {"chunks_pending": 1, "chunks_embedded": 1}
        assert run(fake.embed_pending()) == {"chunks_pending": 0, "chunks_embedded": 0}
        hits = run(fake.semantic_search("volatility", top_k=2))
        assert len(hits) == 1 and hits[0].document_id == doc.id


def test_embedding_provider_failure_still_stores_document():
    class FailingEmbeddings(FakeEmbeddings):
        async def embed(self, texts):
            raise AIProviderError("provider down", code="embedding_provider_error")

    with SessionLocal() as db:
        service = RagService(db, embeddings=FailingEmbeddings())
        doc, created, chunks, embedded = run(
            service.ingest_pages(title="Volatility note", pages=[(None, _VOL_DOC)], doc_type="uploaded_text")
        )
        assert created is True and chunks == 1 and embedded == 0
        assert service.get_document(doc.id).chunk_count == 1


def test_ingest_requires_pages():
    with SessionLocal() as db:
        service = RagService(db, embeddings=FakeEmbeddings())
        with pytest.raises(ValidationError):
            run(service.ingest_pages(title="Empty", pages=[], doc_type="uploaded_text"))


# --- API endpoints ----------------------------------------------------------

def test_rag_search_endpoint_requires_auth_and_embeddings(client, auth_headers):
    assert client.post("/api/rag/search", json={"query": "volatility"}).status_code == 401
    response = client.post("/api/rag/search", headers=auth_headers, json={"query": "volatility"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "embeddings_not_configured"
    assert "OPENAI_API_KEY" in response.json()["error"]["message"]


def test_rag_document_endpoints_require_admin(client):
    assert client.get("/api/rag/documents").status_code == 403
    assert client.post("/api/rag/documents/seed").status_code == 403
    assert client.post("/api/rag/embed-pending").status_code == 403
    assert client.post("/api/rag/documents", files={"file": ("note.txt", b"content", "text/plain")}).status_code == 403
    assert client.delete("/api/rag/documents/not-a-uuid").status_code == 403


def test_seed_documents_endpoint_is_idempotent(client, admin_headers, monkeypatch):
    first = client.post("/api/rag/documents/seed", headers=admin_headers)
    assert first.status_code == 200
    body = first.json()
    assert body["created"] == len(SEED_DOCUMENTS)
    assert body["existing"] == 0
    assert body["chunks_created"] >= len(SEED_DOCUMENTS)
    assert body["embedded_chunks"] == 0 and body["embeddings_configured"] is False
    assert "OPENAI_API_KEY" in body["message"]

    second = client.post("/api/rag/documents/seed", headers=admin_headers).json()
    assert second["created"] == 0 and second["existing"] == len(SEED_DOCUMENTS) and second["chunks_created"] == 0

    listing = client.get("/api/rag/documents", headers=admin_headers).json()
    assert listing["total"] == len(SEED_DOCUMENTS)
    seeded = next(item for item in listing["items"] if item["title"] == "Volatility and standard deviation")
    assert seeded["doc_type"] == "fundlens_guide" and seeded["is_active"] is True
    assert seeded["chunk_count"] >= 1
    assert seeded["page_count"] is None


def test_upload_list_delete_document_endpoints(client, admin_headers):
    files = {"file": ("sebi_note.txt", b"Regulatory note about expense ratio disclosure and TER limits.", "text/plain")}
    data = {"title": "Expense ratio note", "source": "Test upload", "doc_type": "regulatory_note", "publication_date": "2025-06-01"}
    created = client.post("/api/rag/documents", headers=admin_headers, files=files, data=data)
    assert created.status_code == 201
    doc = created.json()
    assert doc["title"] == "Expense ratio note"
    assert doc["doc_type"] == "regulatory_note"
    assert doc["publication_date"] == "2025-06-01"
    assert doc["file_name"] == "sebi_note.txt"
    assert doc["chunk_count"] == 1

    duplicate = client.post("/api/rag/documents", headers=admin_headers, files=files, data=data)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "duplicate_document"
    assert duplicate.json()["error"]["details"]["document_id"] == doc["id"]

    bad_type = client.post(
        "/api/rag/documents",
        headers=admin_headers,
        files={"file": ("page.html", b"<html></html>", "text/html")},
    )
    assert bad_type.status_code == 422
    bad_date = client.post(
        "/api/rag/documents",
        headers=admin_headers,
        files={"file": ("a.txt", b"Some unique content for bad date test", "text/plain")},
        data={"publication_date": "01-06-2025"},
    )
    assert bad_date.status_code == 422

    deleted = client.delete(f"/api/rag/documents/{doc['id']}", headers=admin_headers)
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True
    assert client.get("/api/rag/documents", headers=admin_headers).json()["total"] == 0
    assert client.delete(f"/api/rag/documents/{uuid.uuid4()}", headers=admin_headers).status_code == 404
    assert client.delete("/api/rag/documents/not-a-uuid", headers=admin_headers).status_code == 422


def test_embed_pending_and_search_end_to_end(client, admin_headers, auth_headers, monkeypatch):
    import app.services.rag_service as rag_service_module

    client.post("/api/rag/documents/seed", headers=admin_headers)
    assert client.post("/api/rag/embed-pending", headers=admin_headers).status_code == 503

    monkeypatch.setattr(rag_service_module, "EmbeddingService", FakeEmbeddings)
    pending = client.post("/api/rag/embed-pending", headers=admin_headers)
    assert pending.status_code == 200
    body = pending.json()
    assert body["chunks_pending"] > 0 and body["chunks_embedded"] == body["chunks_pending"]
    assert client.post("/api/rag/embed-pending", headers=admin_headers).json()["chunks_pending"] == 0

    search = client.post("/api/rag/search", headers=auth_headers, json={"query": "how is volatility measured", "top_k": 3})
    assert search.status_code == 200
    result = search.json()
    assert result["mode"] == "vector" and 1 <= len(result["items"]) <= 3
    for hit in result["items"]:
        assert hit["similarity"] == pytest.approx(1.0, abs=1e-3)
        assert "volatility" in hit["content"].lower()
        assert hit["chunk_index"] is not None

    none_found = client.post(
        "/api/rag/search", headers=auth_headers, json={"query": "something unrelated to keywords", "top_k": 3}
    ).json()
    assert none_found["items"] == []
