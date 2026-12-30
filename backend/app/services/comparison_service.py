"""Comparison engine and saved-comparison management."""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ValidationError
from app.models.comparison import Comparison, ComparisonFund
from app.models.fund import MutualFund
from app.repositories.fund_repository import FundRepository
from app.schemas.comparison import (
    ComparedFund,
    ComparisonCreate,
    ComparisonResponse,
    ComparisonUpdate,
    SavedComparison,
    SavedComparisonDetail,
    SavedComparisonListResponse,
)
from app.schemas.fund import FundSummary
from app.services.metrics_service import MetricsService

DISCLAIMER = (
    "Educational information only. Historical performance does not guarantee future results "
    "and is not a recommendation to buy, sell or hold any fund."
)

# (key, label, window, metric key inside window, direction)
_HIGHLIGHT_SPECS: list[tuple[str, str, str, str, str]] = [
    ("highest_3y_cagr", "Highest 3Y CAGR", "3Y", "cagr", "max"),
    ("lowest_3y_cagr", "Lowest 3Y CAGR", "3Y", "cagr", "min"),
    ("highest_5y_cagr", "Highest 5Y CAGR", "5Y", "cagr", "max"),
    ("lowest_volatility_3y", "Lowest 3Y volatility", "3Y", "volatility", "min"),
    ("highest_sharpe_3y", "Highest 3Y Sharpe ratio", "3Y", "sharpe", "max"),
    ("smallest_max_drawdown_3y", "Smallest 3Y maximum drawdown", "3Y", "max_drawdown", "max"),
    ("lowest_volatility_5y", "Lowest 5Y volatility", "5Y", "volatility", "min"),
    ("highest_sharpe_5y", "Highest 5Y Sharpe ratio", "5Y", "sharpe", "max"),
    ("smallest_max_drawdown_5y", "Smallest 5Y maximum drawdown", "5Y", "max_drawdown", "max"),
    ("highest_1y_return", "Highest 1Y return", "1Y", "cagr", "max"),
]


def _metric_value(payload: dict[str, Any], window_key: str, metric_key: str) -> float | None:
    window = (payload.get("windows") or {}).get(window_key)
    if not isinstance(window, dict):
        return None
    metric = window.get(metric_key)
    if not isinstance(metric, dict) or metric.get("status") != "ok":
        return None
    value = metric.get("value")
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def extract_summary(payload: dict[str, Any]) -> dict[str, Any]:
    """Compact factual summary of verified metrics (decimal fractions)."""
    period = payload.get("period_returns") or {}
    rolling = payload.get("rolling_returns") or {}

    def _period(label: str, field: str = "value") -> float | None:
        item = period.get(label)
        if isinstance(item, dict) and item.get("status") == "ok":
            value = item.get(field)
            return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        return None

    def _rolling(label: str, field: str) -> float | None:
        item = rolling.get(label)
        if isinstance(item, dict) and item.get("status") == "ok":
            value = item.get(field)
            return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None
        return None

    return {
        "status": payload.get("status"),
        "as_of_date": payload.get("as_of_date"),
        "history_start_date": payload.get("history_start_date"),
        "history_end_date": payload.get("history_end_date"),
        "data_points": payload.get("data_points"),
        "return_1y": _period("1Y"),
        "return_3y": _period("3Y"),
        "return_5y": _period("5Y"),
        "cagr_1y": _metric_value(payload, "1Y", "cagr"),
        "cagr_3y": _metric_value(payload, "3Y", "cagr"),
        "cagr_5y": _metric_value(payload, "5Y", "cagr"),
        "cagr_since_inception": _metric_value(payload, "since_inception", "cagr"),
        "volatility_1y": _metric_value(payload, "1Y", "volatility"),
        "volatility_3y": _metric_value(payload, "3Y", "volatility"),
        "volatility_5y": _metric_value(payload, "5Y", "volatility"),
        "sharpe_1y": _metric_value(payload, "1Y", "sharpe"),
        "sharpe_3y": _metric_value(payload, "3Y", "sharpe"),
        "sharpe_5y": _metric_value(payload, "5Y", "sharpe"),
        "max_drawdown_1y": _metric_value(payload, "1Y", "max_drawdown"),
        "max_drawdown_3y": _metric_value(payload, "3Y", "max_drawdown"),
        "max_drawdown_5y": _metric_value(payload, "5Y", "max_drawdown"),
        "rolling_1y_median": _rolling("1Y", "median"),
        "rolling_3y_median": _rolling("3Y", "median"),
        "rolling_3y_pct_positive": _rolling("3Y", "pct_positive"),
        "rolling_3y_min": _rolling("3Y", "min"),
        "rolling_3y_max": _rolling("3Y", "max"),
        "rolling_5y_median": _rolling("5Y", "median"),
        "rolling_5y_pct_positive": _rolling("5Y", "pct_positive"),
    }


class ComparisonService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.funds = FundRepository(db)
        self.metrics = MetricsService(db)

    # -- live comparison ----------------------------------------------------
    def compare(self, fund_ids: list[uuid.UUID]) -> ComparisonResponse:
        ordered = list(dict.fromkeys(fund_ids))
        if len(ordered) < 2 or len(ordered) > 6:
            raise ValidationError("Select between 2 and 6 distinct funds to compare.")
        if len(ordered) != len(fund_ids):
            raise ValidationError("fund_ids must be distinct.")
        funds = self.funds.get_many(ordered)
        if len(funds) != len(ordered):
            found = {f.id for f in funds}
            missing = [str(fid) for fid in ordered if fid not in found]
            raise NotFoundError("One or more funds were not found.", details={"missing_fund_ids": missing})

        compared: list[ComparedFund] = []
        for fund in funds:
            payload, _cached_row, from_cache = self.metrics.get_or_compute_detailed(fund)
            compared.append(
                ComparedFund(
                    fund=FundSummary.model_validate(fund),
                    summary=extract_summary(payload),
                    metrics=payload,
                    cached=from_cache,
                )
            )
        return ComparisonResponse(
            funds=compared,
            highlights=self._highlights(compared),
            generated_at=datetime.now(timezone.utc),
            source="FundLens analytics engine",
            disclaimer=DISCLAIMER,
        )

    @staticmethod
    def _highlights(compared: list[ComparedFund]) -> dict[str, Any]:
        highlights: dict[str, Any] = {}
        for key, label, window_key, metric_key, direction in _HIGHLIGHT_SPECS:
            candidates: list[tuple[float, ComparedFund]] = []
            for item in compared:
                value = _metric_value(item.metrics, window_key, metric_key)
                if value is not None:
                    candidates.append((value, item))
            if len(candidates) < 2:
                continue
            best_value = max(v for v, _ in candidates) if direction == "max" else min(v for v, _ in candidates)
            winners = [item for value, item in candidates if math.isclose(value, best_value, rel_tol=1e-9, abs_tol=1e-12)]
            highlights[key] = {
                "label": label,
                "window": window_key,
                "metric": metric_key,
                "direction": direction,
                "basis": "factual historical metric only; not an investment recommendation",
                "value": best_value,
                "funds": [
                    {
                        "fund_id": str(item.fund.id),
                        "scheme_code": item.fund.scheme_code,
                        "scheme_name": item.fund.scheme_name,
                    }
                    for item in winners
                ],
            }
        return highlights

    # -- saved comparisons --------------------------------------------------
    def _get_owned(self, user_id: uuid.UUID, comparison_id: uuid.UUID) -> Comparison:
        row = self.db.scalar(
            select(Comparison).where(Comparison.id == comparison_id, Comparison.user_id == user_id)
        )
        if row is None:
            raise NotFoundError("Saved comparison not found.", details={"comparison_id": str(comparison_id)})
        return row

    def _to_saved(self, row: Comparison) -> SavedComparison:
        ordered_members = sorted(row.members, key=lambda m: (m.position, str(m.fund_id)))
        fund_ids = [m.fund_id for m in ordered_members]
        funds = self.funds.get_many(fund_ids)
        return SavedComparison(
            id=row.id,
            name=row.name,
            notes=row.notes,
            created_at=row.created_at,
            updated_at=row.updated_at,
            fund_ids=[f.id for f in funds],
            funds=[FundSummary.model_validate(f) for f in funds],
        )

    def create(self, user_id: uuid.UUID, payload: ComparisonCreate) -> SavedComparison:
        ordered = list(dict.fromkeys(payload.fund_ids))
        if len(ordered) != len(payload.fund_ids) or not (2 <= len(ordered) <= 6):
            raise ValidationError("A comparison must contain between 2 and 6 distinct funds.")
        funds = self.funds.get_many(ordered)
        if len(funds) != len(ordered):
            found = {f.id for f in funds}
            raise NotFoundError(
                "One or more funds were not found.",
                details={"missing_fund_ids": [str(fid) for fid in ordered if fid not in found]},
            )
        row = Comparison(user_id=user_id, name=payload.name.strip(), notes=(payload.notes or None))
        self.db.add(row)
        self.db.flush()
        for position, fund_id in enumerate(ordered):
            self.db.add(ComparisonFund(comparison_id=row.id, fund_id=fund_id, position=position))
        self.db.commit()
        self.db.refresh(row)
        return self._to_saved(row)

    def list(self, user_id: uuid.UUID, *, page: int = 1, page_size: int = 20) -> SavedComparisonListResponse:
        page = max(1, page)
        page_size = max(1, min(page_size, 50))
        total = int(
            self.db.scalar(select(func.count()).select_from(Comparison).where(Comparison.user_id == user_id)) or 0
        )
        rows = list(
            self.db.scalars(
                select(Comparison)
                .where(Comparison.user_id == user_id)
                .order_by(Comparison.updated_at.desc(), Comparison.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
        )
        return SavedComparisonListResponse(
            items=[self._to_saved(row) for row in rows],
            total=total,
            page=page,
            page_size=page_size,
            pages=max(1, math.ceil(total / page_size)) if total else 0,
        )

    def get(self, user_id: uuid.UUID, comparison_id: uuid.UUID) -> SavedComparisonDetail:
        row = self._get_owned(user_id, comparison_id)
        saved = self._to_saved(row)
        fund_ids = [f.id for f in saved.funds]
        comparison = self.compare(fund_ids) if 2 <= len(fund_ids) <= 6 else None
        return SavedComparisonDetail(**saved.model_dump(), comparison=comparison)

    def update(self, user_id: uuid.UUID, comparison_id: uuid.UUID, payload: ComparisonUpdate) -> SavedComparison:
        row = self._get_owned(user_id, comparison_id)
        if payload.name is not None:
            cleaned = payload.name.strip()
            if not cleaned:
                raise ValidationError("name cannot be blank")
            row.name = cleaned
        if payload.notes is not None:
            row.notes = payload.notes.strip() or None
        self.db.commit()
        self.db.refresh(row)
        return self._to_saved(row)

    def delete(self, user_id: uuid.UUID, comparison_id: uuid.UUID) -> bool:
        row = self._get_owned(user_id, comparison_id)
        self.db.delete(row)
        self.db.commit()
        return True
