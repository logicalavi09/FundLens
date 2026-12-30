"""Mutual fund explorer and analytics endpoints (public)."""

from __future__ import annotations

import math
import uuid
from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.exceptions import NotFoundError
from app.repositories.fund_repository import FundRepository, NavRepository
from app.schemas.fund import (
    FundDetail,
    FundFiltersResponse,
    FundListResponse,
    FundSummary,
    MetricsPayload,
    MetricsResponse,
    NavHistoryResponse,
    NavPoint,
)
from app.services.metrics_service import MetricsService

router = APIRouter(prefix="/funds", tags=["funds"])


def _get_fund_or_404(db: Session, fund_id: uuid.UUID):
    fund = FundRepository(db).get(fund_id)
    if fund is None:
        raise NotFoundError("Fund not found.", details={"fund_id": str(fund_id)})
    return fund


@router.get("", response_model=FundListResponse)
def list_funds(
    db: Session = Depends(get_db),
    search: str | None = Query(default=None, max_length=120),
    category: str | None = Query(default=None, max_length=120),
    amc: str | None = Query(default=None, max_length=120),
    plan: Literal["Direct", "Regular"] | None = Query(default=None),
    has_history: bool | None = Query(default=None),
    sort: Literal["name", "name_desc", "nav_points", "latest_nav_date"] = Query(default="name"),
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=20, ge=1, le=100),
) -> FundListResponse:
    repo = FundRepository(db)
    items, total = repo.list(
        search=search, category=category, amc=amc, plan=plan, has_history=has_history,
        sort=sort, page=page, page_size=page_size,
    )
    return FundListResponse(
        items=[FundSummary.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
        pages=math.ceil(total / page_size) if total else 0,
    )


@router.get("/filters", response_model=FundFiltersResponse)
def fund_filters(db: Session = Depends(get_db)) -> FundFiltersResponse:
    repo = FundRepository(db)
    facets = repo.facets()
    return FundFiltersResponse(
        categories=facets["categories"], amcs=facets["amcs"], plans=facets["plans"], stats=repo.stats()
    )


@router.get("/{fund_id}", response_model=FundDetail)
def get_fund(fund_id: uuid.UUID, db: Session = Depends(get_db)) -> FundDetail:
    fund = _get_fund_or_404(db, fund_id)
    return FundDetail.model_validate(fund)


@router.get("/{fund_id}/nav", response_model=NavHistoryResponse)
def get_fund_nav(
    fund_id: uuid.UUID,
    db: Session = Depends(get_db),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    max_points: int = Query(default=3000, ge=10, le=10000),
) -> NavHistoryResponse:
    fund = _get_fund_or_404(db, fund_id)
    if start_date and end_date and start_date > end_date:
        raise NotFoundError("start_date must be on or before end_date.", code="validation_error", status_code=422)
    series = NavRepository(db).get_series(fund.id, start_date=start_date, end_date=end_date)
    trimmed = series[-max_points:] if len(series) > max_points else series
    return NavHistoryResponse(
        fund_id=fund.id,
        scheme_code=fund.scheme_code,
        scheme_name=fund.scheme_name,
        count=len(series),
        start_date=trimmed[0][0] if trimmed else None,
        end_date=trimmed[-1][0] if trimmed else None,
        source=fund.data_source or "AMFI",
        items=[NavPoint(date=d, nav=n) for d, n in trimmed],
    )


@router.get("/{fund_id}/metrics", response_model=MetricsResponse)
def get_fund_metrics(
    fund_id: uuid.UUID,
    db: Session = Depends(get_db),
    refresh: bool = Query(default=False),
) -> MetricsResponse:
    fund = _get_fund_or_404(db, fund_id)
    payload, cached_row, from_cache = MetricsService(db).get_or_compute_detailed(fund, refresh=refresh)
    return MetricsResponse(
        fund_id=fund.id,
        scheme_code=fund.scheme_code,
        scheme_name=fund.scheme_name,
        computed_at=cached_row.computed_at if cached_row is not None else None,
        cached=from_cache,
        metrics=MetricsPayload.model_validate(payload),
    )
