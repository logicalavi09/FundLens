"""Pydantic schemas for funds, NAV history and metrics."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class FundSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    scheme_code: int
    scheme_name: str
    fund_name: str | None = None
    amc_name: str | None = None
    category: str | None = None
    plan: str | None = None
    option: str | None = None
    is_growth: bool = False
    latest_nav: float | None = None
    latest_nav_date: date | None = None
    nav_points: int = 0
    history_start_date: date | None = None
    history_end_date: date | None = None
    data_source: str = "AMFI"


class FundDetail(FundSummary):
    scheme_type: str | None = None
    isin_growth: str | None = None
    isin_reinvestment: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class FundListResponse(BaseModel):
    items: list[FundSummary]
    total: int
    page: int
    page_size: int
    pages: int


class FundFiltersResponse(BaseModel):
    categories: list[str]
    amcs: list[str]
    plans: list[str]
    stats: dict[str, Any]


class NavPoint(BaseModel):
    date: date
    nav: float


class NavHistoryResponse(BaseModel):
    fund_id: uuid.UUID
    scheme_code: int
    scheme_name: str
    count: int
    start_date: date | None = None
    end_date: date | None = None
    source: str = "AMFI"
    items: list[NavPoint]


class MetricResult(BaseModel):
    """Metric result. `status` is 'ok', 'insufficient_data' or 'partial'; extra fields are preserved."""

    model_config = ConfigDict(extra="allow")

    status: str
    value: float | None = None
    reason: str | None = None


class WindowMetrics(BaseModel):
    model_config = ConfigDict(extra="allow")

    status: str
    years: int | None = None
    start_date: str | None = None
    end_date: str | None = None
    calendar_days: int | None = None
    cagr: MetricResult | None = None
    volatility: MetricResult | None = None
    sharpe: MetricResult | None = None
    max_drawdown: MetricResult | None = None


class MetricsPayload(BaseModel):
    model_config = ConfigDict(extra="allow")

    schema_version: str | None = None
    status: str
    reason: str | None = None
    as_of_date: str | None = None
    history_start_date: str | None = None
    history_end_date: str | None = None
    data_points: int = 0
    period_returns: dict[str, MetricResult] = Field(default_factory=dict)
    windows: dict[str, WindowMetrics] = Field(default_factory=dict)
    rolling_returns: dict[str, Any] = Field(default_factory=dict)
    methodology: dict[str, Any] = Field(default_factory=dict)


class MetricsResponse(BaseModel):
    fund_id: uuid.UUID
    scheme_code: int
    scheme_name: str
    computed_at: datetime | None = None
    cached: bool = False
    source: Literal["backend-analytics-engine"] = "backend-analytics-engine"
    metrics: MetricsPayload
