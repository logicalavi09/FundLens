"""RAG document processing, storage and semantic retrieval."""

from __future__ import annotations

import hashlib
import io
import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import cast, func, literal, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.core.exceptions import (
    AIProviderError,
    EmbeddingNotConfiguredError,
    NotFoundError,
    ValidationError,
)
from app.core.logging import get_logger
from app.models.comparison import DocumentChunk, KnowledgeDocument
from app.services.embedding_service import EmbeddingService

logger = get_logger(__name__)

_ALLOWED_TEXT_EXTENSIONS = (".txt", ".md", ".markdown")
_MAX_CHUNKS_PER_DOCUMENT = 5000
_EMBED_BATCH = 32

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "these", "those", "from", "into", "about",
    "your", "you", "are", "was", "were", "will", "would", "can", "could", "should", "have",
    "has", "had", "not", "but", "its", "their", "there", "here", "than", "then", "also",
    "been", "being", "more", "most", "some", "such", "only", "over", "under", "between",
    "what", "when", "which", "where", "who", "why", "how", "does", "did", "doing", "explain",
    "tell", "show", "give", "please", "much", "many", "any", "all", "one", "two",
}


def _keyword_tokens(query: str) -> list[str]:
    tokens = [
        token
        for token in re.findall(r"[a-z0-9]+", (query or "").lower())
        if len(token) >= 3 and token not in _STOPWORDS
    ]
    deduped: list[str] = []
    for token in tokens:
        if token not in deduped:
            deduped.append(token)
    return deduped[:12]




@dataclass
class ParsedDocument:
    pages: list[tuple[int | None, str]] = field(default_factory=list)
    page_count: int | None = None


@dataclass
class RetrievedChunk:
    document_id: uuid.UUID
    title: str
    source: str | None
    doc_type: str | None
    publication_date: date | None
    page_number: int | None
    chunk_index: int | None
    similarity: float
    content: str

    def as_source(self) -> dict[str, Any]:
        return {
            "document_id": self.document_id,
            "title": self.title,
            "source": self.source,
            "doc_type": self.doc_type,
            "publication_date": self.publication_date,
            "page_number": self.page_number,
            "chunk_index": self.chunk_index,
            "similarity": round(float(self.similarity), 4),
        }


# ---------------------------------------------------------------------------
# Text processing
# ---------------------------------------------------------------------------

def clean_text(text: str) -> str:
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ").replace("\ufeff", "")
    text = _CONTROL_CHARS.sub(" ", text)
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in text.split("\n")]
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def approx_token_count(text: str) -> int:
    return max(1, len(text) // 4)


def parse_upload(filename: str | None, data: bytes) -> ParsedDocument:
    """Extract clean text pages from a PDF, TXT or Markdown upload."""
    if not data:
        raise ValidationError("The uploaded file is empty.")
    name = (filename or "").strip().lower()
    is_pdf = data[:5] == b"%PDF-" or name.endswith(".pdf")

    if is_pdf:
        try:
            from pypdf import PdfReader

            reader = PdfReader(io.BytesIO(data))
        except Exception as exc:  # noqa: BLE001
            raise ValidationError("Could not read the PDF file. It may be corrupted or password-protected.") from exc
        if reader.is_encrypted:
            raise ValidationError("Password-protected PDFs are not supported.")
        pages: list[tuple[int | None, str]] = []
        total_pages = len(reader.pages)
        for number, page in enumerate(reader.pages, start=1):
            try:
                raw = page.extract_text() or ""
            except Exception:  # noqa: BLE001
                raw = ""
            cleaned = clean_text(raw)
            if cleaned:
                pages.append((number, cleaned))
        if not pages:
            raise ValidationError(
                "No extractable text was found in this PDF (it may be a scanned image). OCR is not supported; "
                "upload a text-based PDF or a TXT/Markdown file instead."
            )
        return ParsedDocument(pages=pages, page_count=total_pages)

    if not name or name.endswith(_ALLOWED_TEXT_EXTENSIONS):
        decoded = data.decode("utf-8", errors="replace")
        cleaned = clean_text(decoded)
        if not cleaned:
            raise ValidationError("The uploaded file contains no usable text.")
        return ParsedDocument(pages=[(None, cleaned)], page_count=None)

    raise ValidationError("Unsupported file type. Upload a PDF, TXT or Markdown (.md) file.")


def chunk_text(text: str, chunk_size: int = 1000, overlap: int = 150) -> list[str]:
    """Split text into overlapping chunks of roughly `chunk_size` characters."""
    cleaned = clean_text(text)
    if not cleaned:
        return []
    chunk_size = max(100, int(chunk_size))
    overlap = max(0, min(int(overlap), chunk_size // 2))
    if len(cleaned) <= chunk_size:
        return [cleaned.replace("\n", " ")]

    words: list[str] = []
    for word in cleaned.split():
        if len(word) > chunk_size:
            words.extend(word[i:i + chunk_size] for i in range(0, len(word), chunk_size))
        else:
            words.append(word)
    chunks: list[str] = []
    start = 0
    while start < len(words) and len(chunks) < _MAX_CHUNKS_PER_DOCUMENT:
        length = 0
        end = start
        while end < len(words):
            addition = len(words[end]) + (1 if end > start else 0)
            if end > start and length + addition > chunk_size:
                break
            length += addition
            end += 1
        chunks.append(" ".join(words[start:end]))
        if end >= len(words):
            break
        back_len = 0
        new_start = end
        while new_start > start + 1 and back_len < overlap:
            new_start -= 1
            back_len += len(words[new_start]) + 1
        start = new_start if new_start > start else end
    return chunks


def chunk_pages(pages: list[tuple[int | None, str]], *, chunk_size: int, overlap: int) -> list[tuple[int | None, str]]:
    result: list[tuple[int | None, str]] = []
    for page_number, text in pages:
        for piece in chunk_text(text, chunk_size=chunk_size, overlap=overlap):
            result.append((page_number, piece))
            if len(result) >= _MAX_CHUNKS_PER_DOCUMENT:
                return result
    return result


def content_hash(pages: list[tuple[int | None, str]]) -> str:
    """Hash of whitespace-normalised text, so formatting-only edits dedupe."""
    digest = hashlib.sha256()
    for _, text in pages:
        normalized = re.sub(r"\s+", " ", clean_text(text)).strip()
        digest.update(normalized.encode("utf-8"))
        digest.update(b"\x00")
    return digest.hexdigest()


# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------

class RagService:
    def __init__(self, db: Session, *, settings: Settings | None = None, embeddings: EmbeddingService | None = None) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self.embeddings = embeddings or EmbeddingService(settings=self.settings)

    # -- documents ----------------------------------------------------------
    def list_documents(self) -> list[KnowledgeDocument]:
        stmt = select(KnowledgeDocument).order_by(KnowledgeDocument.created_at.desc())
        return list(self.db.scalars(stmt).all())

    def count_documents(self) -> int:
        return int(self.db.scalar(select(func.count()).select_from(KnowledgeDocument)) or 0)

    def get_document(self, document_id: uuid.UUID) -> KnowledgeDocument:
        doc = self.db.get(KnowledgeDocument, document_id)
        if doc is None:
            raise NotFoundError("Document not found.", details={"document_id": str(document_id)})
        return doc

    def delete_document(self, document_id: uuid.UUID) -> None:
        doc = self.get_document(document_id)
        self.db.delete(doc)
        self.db.commit()

    async def ingest_pages(
        self,
        *,
        title: str,
        pages: list[tuple[int | None, str]],
        doc_type: str,
        source: str | None = None,
        publication_date: date | None = None,
        file_name: str | None = None,
        page_count: int | None = None,
        uploaded_by: uuid.UUID | None = None,
    ) -> tuple[KnowledgeDocument, bool, int, int]:
        """Store a document and its chunks. Returns (doc, created, chunks_created, embedded_count)."""
        if not pages:
            raise ValidationError("Document contains no extractable text.")
        digest = content_hash(pages)
        existing = self.db.scalar(select(KnowledgeDocument).where(KnowledgeDocument.content_hash == digest))
        if existing is not None:
            return existing, False, 0, 0

        pieces = chunk_pages(pages, chunk_size=self.settings.rag_chunk_size, overlap=self.settings.rag_chunk_overlap)
        if not pieces:
            raise ValidationError("Document contains no usable text chunks.")

        vectors: list[list[float] | None] = [None] * len(pieces)
        if self.embeddings.is_configured:
            try:
                for start in range(0, len(pieces), _EMBED_BATCH):
                    batch = pieces[start:start + _EMBED_BATCH]
                    batch_vectors = await self.embeddings.embed([text for _, text in batch])
                    for offset, vector in enumerate(batch_vectors):
                        vectors[start + offset] = vector
            except AIProviderError as exc:
                logger.warning(
                    "document stored without embeddings (embedding provider failed)",
                    extra={"extra_fields": {"error": exc.message, "code": exc.code}},
                )
                vectors = [None] * len(pieces)

        doc = KnowledgeDocument(
            id=uuid.uuid4(),
            title=title.strip()[:300],
            source=source,
            doc_type=doc_type,
            publication_date=publication_date,
            file_name=file_name,
            content_hash=digest,
            page_count=page_count,
            chunk_count=len(pieces),
            is_active=True,
            uploaded_by=uploaded_by,
        )
        self.db.add(doc)
        self.db.flush()
        embedded = 0
        for index, ((page_number, text), vector) in enumerate(zip(pieces, vectors)):
            if vector is not None:
                embedded += 1
            self.db.add(
                DocumentChunk(
                    document_id=doc.id,
                    chunk_index=index,
                    content=text,
                    token_count=approx_token_count(text),
                    page_number=page_number,
                    metadata_={"doc_type": doc_type, "source": source},
                    embedding=vector,
                )
            )
        self.db.commit()
        self.db.refresh(doc)
        return doc, True, len(pieces), embedded

    async def embed_pending(self) -> dict[str, int]:
        """Embed all chunks of active documents that currently have no vector."""
        self.embeddings.require_configured()
        rows = list(
            self.db.scalars(
                select(DocumentChunk)
                .join(KnowledgeDocument, KnowledgeDocument.id == DocumentChunk.document_id)
                .where(KnowledgeDocument.is_active.is_(True), DocumentChunk.embedding.is_(None))
                .order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)
            ).all()
        )
        embedded = 0
        for start in range(0, len(rows), _EMBED_BATCH):
            batch = rows[start:start + _EMBED_BATCH]
            vectors = await self.embeddings.embed([row.content for row in batch])
            for row, vector in zip(batch, vectors):
                row.embedding = vector
                embedded += 1
            self.db.commit()
        return {"chunks_pending": len(rows), "chunks_embedded": embedded}

    # -- retrieval ----------------------------------------------------------
    def _to_chunk(self, chunk: DocumentChunk, doc: KnowledgeDocument, similarity: float) -> RetrievedChunk:
        return RetrievedChunk(
            document_id=doc.id,
            title=doc.title,
            source=doc.source,
            doc_type=doc.doc_type,
            publication_date=doc.publication_date,
            page_number=chunk.page_number,
            chunk_index=chunk.chunk_index,
            similarity=similarity,
            content=chunk.content,
        )

    def keyword_search(
        self, query: str, *, top_k: int | None = None, min_similarity: float | None = None
    ) -> list[RetrievedChunk]:
        """Lexical fallback retrieval used when embeddings are unavailable or fail.

        Score is the share of query terms (up to four) found in the document title or
        chunk content, capped at 1.0. Deterministic and dependency-free.
        """
        tokens = _keyword_tokens(query)
        if not tokens:
            return []
        k = max(1, min(int(top_k or self.settings.rag_top_k), 10))
        threshold = self.settings.rag_min_similarity if min_similarity is None else float(min_similarity)
        denominator = max(1, min(len(tokens), 4))
        stmt = (
            select(DocumentChunk, KnowledgeDocument)
            .join(KnowledgeDocument, DocumentChunk.document_id == KnowledgeDocument.id)
            .where(KnowledgeDocument.is_active.is_(True))
        )
        scored: list[RetrievedChunk] = []
        for chunk, doc in self.db.execute(stmt).all():
            haystack = f"{doc.title or ''}\n{chunk.content or ''}".lower()
            matched = sum(1 for token in tokens if token in haystack)
            if matched == 0:
                continue
            score = min(1.0, matched / denominator)
            if score + 1e-9 < threshold:
                continue
            scored.append(self._to_chunk(chunk, doc, round(score, 4)))
        scored.sort(key=lambda hit: (-hit.similarity, str(hit.document_id), hit.chunk_index or 0))
        return scored[:k]

    def search_by_vector(
        self, embedding: list[float], *, top_k: int | None = None, min_similarity: float | None = None
    ) -> list[RetrievedChunk]:
        k = max(1, min(int(top_k or self.settings.rag_top_k), 10))
        threshold = self.settings.rag_min_similarity if min_similarity is None else min_similarity
        # Explicit CAST through the pgvector type: psycopg sends the vector as text and
        # PostgreSQL needs the cast to resolve the `<=>` cosine-distance operator.
        vector_type = DocumentChunk.__table__.c.embedding.type
        query_vector = cast(literal(list(embedding), type_=vector_type), vector_type)
        distance = DocumentChunk.embedding.cosine_distance(query_vector)
        stmt = (
            select(DocumentChunk, KnowledgeDocument, distance.label("distance"))
            .join(KnowledgeDocument, KnowledgeDocument.id == DocumentChunk.document_id)
            .where(KnowledgeDocument.is_active.is_(True), DocumentChunk.embedding.is_not(None))
            .order_by(distance)
            .limit(k)
        )
        hits: list[RetrievedChunk] = []
        for chunk, doc, dist in self.db.execute(stmt).all():
            similarity = 1.0 - float(dist)
            if similarity >= threshold:
                hits.append(self._to_chunk(chunk, doc, similarity))
        return hits

    async def semantic_search(
        self, query: str, *, top_k: int | None = None, min_similarity: float | None = None
    ) -> list[RetrievedChunk]:
        self.embeddings.require_configured()
        cleaned = (query or "").strip()
        if not cleaned:
            return []
        vectors = await self.embeddings.embed([cleaned])
        return self.search_by_vector(vectors[0], top_k=top_k, min_similarity=min_similarity)
