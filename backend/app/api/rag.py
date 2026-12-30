"""RAG document management, seeding and semantic search endpoints."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.database import get_db
from app.core.exceptions import AppError, ValidationError
from app.core.security import AuthenticatedUser
from app.data_pipeline.knowledge_seed import SEED_DOCUMENTS
from app.dependencies import get_current_user, require_admin
from app.schemas.ai import (
    DeleteResponse,
    DocumentListResponse,
    DocumentOut,
    RagSearchHit,
    RagSearchRequest,
    RagSearchResponse,
    SeedDocumentsResponse,
)
from app.services.embedding_service import EmbeddingService
from app.services.rag_service import RagService, parse_upload

router = APIRouter(prefix="/rag", tags=["rag"])

_ALLOWED_DOC_TYPES = {"uploaded_pdf", "uploaded_text", "regulatory_note", "fundlens_guide", "amfi_note"}


@router.post("/search", response_model=RagSearchResponse)
async def rag_search(
    payload: RagSearchRequest,
    _user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> RagSearchResponse:
    service = RagService(db, settings=get_settings())
    hits = await service.semantic_search(payload.query, top_k=payload.top_k, min_similarity=payload.min_similarity)
    return RagSearchResponse(
        query=payload.query,
        mode="vector",
        items=[
            RagSearchHit(
                document_id=hit.document_id,
                title=hit.title,
                source=hit.source,
                doc_type=hit.doc_type,
                publication_date=hit.publication_date,
                page_number=hit.page_number,
                chunk_index=hit.chunk_index,
                similarity=round(hit.similarity, 4),
                content=hit.content,
            )
            for hit in hits
        ],
    )


@router.get("/documents", response_model=DocumentListResponse)
def list_documents(
    _admin: Annotated[None, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> DocumentListResponse:
    docs = RagService(db, settings=get_settings()).list_documents()
    return DocumentListResponse(items=[DocumentOut.model_validate(doc) for doc in docs], total=len(docs))


@router.post("/documents", response_model=DocumentOut, status_code=201)
async def upload_document(
    _admin: Annotated[None, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    source: str | None = Form(default=None),
    doc_type: str | None = Form(default=None),
    publication_date: str | None = Form(default=None),
) -> DocumentOut:
    settings = get_settings()
    data = await file.read(settings.max_upload_bytes + 1)
    if len(data) > settings.max_upload_bytes:
        raise AppError(
            f"File exceeds the {settings.max_upload_bytes // (1024 * 1024)} MB upload limit.",
            code="file_too_large",
            status_code=413,
        )
    filename = (file.filename or "upload").strip()[:200]
    parsed = parse_upload(filename, data)

    inferred_type = "uploaded_pdf" if (filename.lower().endswith(".pdf") or data[:5] == b"%PDF-") else "uploaded_text"
    final_type = (doc_type or inferred_type).strip().lower()
    if final_type not in _ALLOWED_DOC_TYPES:
        raise ValidationError(f"doc_type must be one of: {', '.join(sorted(_ALLOWED_DOC_TYPES))}")

    pub_date: date | None = None
    if publication_date:
        try:
            pub_date = date.fromisoformat(publication_date.strip())
        except ValueError as exc:
            raise ValidationError("publication_date must be an ISO date (YYYY-MM-DD).") from exc

    final_title = (title or filename).strip()[:300]
    if not final_title:
        raise ValidationError("title cannot be blank")

    service = RagService(db, settings=settings)
    doc, created, _chunks, _embedded = await service.ingest_pages(
        title=final_title,
        pages=parsed.pages,
        doc_type=final_type,
        source=(source or "Admin upload").strip()[:300],
        publication_date=pub_date,
        file_name=filename,
        page_count=parsed.page_count,
        uploaded_by=None,
    )
    if not created:
        raise AppError(
            "This document content already exists in the knowledge base (matched by content hash).",
            code="duplicate_document",
            status_code=409,
            details={"document_id": str(doc.id)},
        )
    return DocumentOut.model_validate(doc)


@router.delete("/documents/{document_id}", response_model=DeleteResponse)
def delete_document(
    document_id: str,
    _admin: Annotated[None, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> DeleteResponse:
    import uuid as _uuid

    try:
        doc_id = _uuid.UUID(document_id)
    except ValueError as exc:
        raise ValidationError("document_id must be a valid UUID.") from exc
    RagService(db, settings=get_settings()).delete_document(doc_id)
    return DeleteResponse(deleted=True, id=str(doc_id))


@router.post("/documents/seed", response_model=SeedDocumentsResponse)
async def seed_documents(
    _admin: Annotated[None, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> SeedDocumentsResponse:
    settings = get_settings()
    embeddings = EmbeddingService(settings=settings)
    service = RagService(db, settings=settings, embeddings=embeddings)
    created = existing = chunks_created = embedded_chunks = 0
    for item in SEED_DOCUMENTS:
        doc, was_created, chunks, embedded = await service.ingest_pages(
            title=item["title"],
            pages=[(None, item["content"])],
            doc_type=item["doc_type"],
            source=item["source"],
            publication_date=item.get("publication_date"),
        )
        if was_created:
            created += 1
            chunks_created += chunks
            embedded_chunks += embedded
        else:
            existing += 1
    if not embeddings.is_configured:
        message = (
            f"Seeded {created} built-in educational documents ({existing} already existed). Embeddings are not "
            "configured: set OPENAI_API_KEY and call POST /api/rag/embed-pending to enable semantic retrieval."
        )
    elif embedded_chunks < chunks_created:
        message = (
            f"Seeded {created} documents ({chunks_created} chunks, {embedded_chunks} embedded). Some chunks "
            "could not be embedded; check the logs and retry POST /api/rag/embed-pending."
        )
    else:
        message = f"Seeded {created} documents ({existing} already existed, {embedded_chunks} chunks embedded)."
    return SeedDocumentsResponse(
        created=created,
        existing=existing,
        chunks_created=chunks_created,
        embedded_chunks=embedded_chunks,
        embeddings_configured=embeddings.is_configured,
        message=message,
    )


@router.post("/embed-pending")
async def embed_pending(
    _admin: Annotated[None, Depends(require_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    service = RagService(db, settings=get_settings())
    result = await service.embed_pending()
    return {
        **result,
        "message": (
            f"Embedded {result['chunks_embedded']} of {result['chunks_pending']} pending chunks."
            if result["chunks_pending"]
            else "No chunks are pending embeddings."
        ),
    }
