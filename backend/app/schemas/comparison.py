"""Pydantic schemas for comparisons and saved comparisons."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.fund import FundSummary


class CompareRequest(BaseModel):
    fund_ids: list[uuid.UUID] = Field(min_length=2, max_length=6, description="2 to 6 distinct fund IDs")

    @field_validator("fund_ids")
    @classmethod
    def _distinct(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(value)) != len(value):
            raise ValueError("fund_ids must be distinct")
        return value


class ComparedFund(BaseModel):
    fund: FundSummary
    summary: dict = Field(description="Verified key metrics for the fund (decimal fractions)")
    metrics: dict = Field(description="Full metrics payload from the analytics engine")
    cached: bool = False


class ComparisonResponse(BaseModel):
    funds: list[ComparedFund]
    highlights: dict = Field(default_factory=dict)
    generated_at: datetime
    source: str = "FundLens analytics engine"
    disclaimer: str = (
        "Educational information only. Historical performance does not guarantee future results "
        "and is not a recommendation to buy, sell or hold any fund."
    )


class ComparisonCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    notes: str | None = Field(default=None, max_length=1000)
    fund_ids: list[uuid.UUID] = Field(min_length=2, max_length=6)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name cannot be blank")
        return cleaned

    @field_validator("fund_ids")
    @classmethod
    def _distinct(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(value)) != len(value):
            raise ValueError("fund_ids must be distinct")
        return value


class ComparisonUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    notes: str | None = Field(default=None, max_length=1000)


class SavedComparison(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    notes: str | None = None
    created_at: datetime
    updated_at: datetime
    fund_ids: list[uuid.UUID] = Field(default_factory=list)
    funds: list[FundSummary] = Field(default_factory=list)


class SavedComparisonListResponse(BaseModel):
    items: list[SavedComparison]
    total: int
    page: int
    page_size: int
    pages: int


class SavedComparisonDetail(SavedComparison):
    comparison: ComparisonResponse | None = None
