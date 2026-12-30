"""Pydantic schemas for AI explanations, chat, RAG and admin endpoints."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class RagSource(BaseModel):
    document_id: uuid.UUID
    title: str
    source: str | None = None
    doc_type: str | None = None
    publication_date: date | None = None
    page_number: int | None = None
    chunk_index: int | None = None
    similarity: float | None = None


class AIStatusResponse(BaseModel):
    provider: str
    model: str | None = None
    configured: bool
    message: str | None = None
    embeddings_configured: bool = False
    embedding_model: str | None = None
    document_count: int = 0
    disclaimer: str


class ExplainRequest(BaseModel):
    fund_ids: list[uuid.UUID] = Field(min_length=1, max_length=4)
    question: str | None = Field(default=None, max_length=1000, description="Optional follow-up focus question")

    @field_validator("question")
    @classmethod
    def _clean_question(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ExplainResponse(BaseModel):
    answer: str
    provider: str
    model: str | None = None
    funds: list[dict[str, Any]] = Field(default_factory=list)
    sources: list[RagSource] = Field(default_factory=list)
    guardrail_triggered: bool = False
    latency_ms: int | None = None
    usage: dict[str, Any] | None = None
    disclaimer: str


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: uuid.UUID | None = None
    fund_ids: list[uuid.UUID] = Field(default_factory=list, max_length=4)

    @field_validator("message")
    @classmethod
    def _strip_message(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("message cannot be blank")
        return cleaned


class ChatMessageOut(BaseModel):
    id: uuid.UUID
    role: str
    content: str
    created_at: datetime
    sources: list[RagSource] = Field(default_factory=list)
    provider: str | None = None
    model: str | None = None


class ChatResponse(BaseModel):
    conversation_id: uuid.UUID
    user_message: ChatMessageOut
    assistant_message: ChatMessageOut
    answer: str
    provider: str
    model: str | None = None
    sources: list[RagSource] = Field(default_factory=list)
    guardrail_triggered: bool = False
    latency_ms: int | None = None
    usage: dict[str, Any] | None = None
    disclaimer: str


class ConversationSummary(BaseModel):
    conversation_id: uuid.UUID
    title: str
    message_count: int
    last_message_at: datetime
    fund_ids: list[uuid.UUID] = Field(default_factory=list)


class ConversationListResponse(BaseModel):
    items: list[ConversationSummary]


class ConversationDetail(BaseModel):
    conversation_id: uuid.UUID
    messages: list[ChatMessageOut]
    fund_ids: list[uuid.UUID] = Field(default_factory=list)


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    source: str | None = None
    doc_type: str
    publication_date: date | None = None
    file_name: str | None = None
    page_count: int | None = None
    chunk_count: int
    is_active: bool
    created_at: datetime


class DocumentListResponse(BaseModel):
    items: list[DocumentOut]
    total: int


class SeedDocumentsResponse(BaseModel):
    created: int
    existing: int
    chunks_created: int
    embedded_chunks: int
    embeddings_configured: bool
    message: str


class RagSearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=1000)
    top_k: int = Field(default=4, ge=1, le=10)
    min_similarity: float | None = Field(default=None, ge=0.0, le=1.0)


class RagSearchHit(BaseModel):
    document_id: uuid.UUID
    title: str
    source: str | None = None
    doc_type: str | None = None
    publication_date: date | None = None
    page_number: int | None = None
    chunk_index: int | None = None
    similarity: float
    content: str


class RagSearchResponse(BaseModel):
    query: str
    mode: Literal["vector"] = "vector"
    items: list[RagSearchHit]


class CsvImportResponse(BaseModel):
    status: str
    filename: str | None = None
    result: dict[str, Any]


class IngestionRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source: str
    mode: str
    status: str
    started_at: datetime
    finished_at: datetime | None = None
    funds_touched: int
    rows_inserted: int
    rows_updated: int
    rows_skipped: int
    details: dict[str, Any] = Field(default_factory=dict)


class IngestionRunListResponse(BaseModel):
    items: list[IngestionRunOut]


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str | None = None
    display_name: str | None = None
    created_at: datetime


class ProfileUpdate(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)

    @field_validator("display_name")
    @classmethod
    def _strip(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("display_name cannot be blank")
        return cleaned


class DeleteResponse(BaseModel):
    deleted: bool = True
    id: str
