"""Metrics service: computes analytics from NAV history and caches in fund_metrics."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.logging import get_logger
from app.models.fund import FundMetrics, MutualFund
from app.repositories.fund_repository import FundRepository, MetricsRepository, NavRepository
from app.services.analytics import METHODOLOGY_VERSION, compute_fund_metrics

logger = get_logger(__name__)


class MetricsService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.funds = FundRepository(db)
        self.navs = NavRepository(db)
        self.metrics = MetricsRepository(db)
        self.settings = get_settings()

    def _is_fresh(self, cached: FundMetrics, latest_date) -> bool:
        if cached.history_end_date != latest_date:
            return False
        if cached.methodology_version != METHODOLOGY_VERSION:
            return False
        computed_at = cached.computed_at
        if computed_at is None:
            return False
        if computed_at.tzinfo is None:
            computed_at = computed_at.replace(tzinfo=timezone.utc)
        ttl = timedelta(hours=self.settings.metrics_cache_ttl_hours)
        return datetime.now(timezone.utc) - computed_at <= ttl

    def get_or_compute(self, fund: MutualFund, *, refresh: bool = False) -> tuple[dict[str, Any], FundMetrics | None]:
        """Return (metrics payload, cached row). Recomputes when NAV history changed."""
        payload, row, _from_cache = self.get_or_compute_detailed(fund, refresh=refresh)
        return payload, row

    def get_or_compute_detailed(
        self, fund: MutualFund, *, refresh: bool = False
    ) -> tuple[dict[str, Any], FundMetrics | None, bool]:
        """Return (payload, stored row, served_from_cache)."""
        latest = self.navs.latest(fund.id)
        cached = self.metrics.get(fund.id)
        if not refresh and cached is not None and latest is not None and self._is_fresh(cached, latest[0]):
            return cached.metrics, cached, True

        series = self.navs.get_series(fund.id)
        payload = compute_fund_metrics(
            series,
            risk_free_rate_annual=self.settings.risk_free_rate_annual,
            trading_days=self.settings.trading_days_per_year,
        )
        if len(series) >= 2:
            cached = self.metrics.upsert(
                fund_id=fund.id,
                as_of_date=series[-1][0],
                history_start_date=series[0][0],
                history_end_date=series[-1][0],
                data_points=len(series),
                methodology_version=METHODOLOGY_VERSION,
                metrics=payload,
            )
            self.db.commit()
            self.db.refresh(cached)
            return payload, cached, False
        return payload, cached, False

    def refresh_all(self, *, fund_ids: list[uuid.UUID] | None = None, only_with_history: bool = True) -> dict[str, int]:
        """Recompute and store metrics for many funds in one transaction."""
        stmt = select(MutualFund)
        if fund_ids is not None:
            stmt = stmt.where(MutualFund.id.in_(fund_ids))
        if only_with_history:
            stmt = stmt.where(MutualFund.nav_points > 0)
        funds = list(self.db.scalars(stmt.order_by(MutualFund.scheme_code)).all())
        computed = 0
        insufficient = 0
        for fund in funds:
            series = self.navs.get_series(fund.id)
            if len(series) < 2:
                insufficient += 1
                continue
            payload = compute_fund_metrics(
                series,
                risk_free_rate_annual=self.settings.risk_free_rate_annual,
                trading_days=self.settings.trading_days_per_year,
            )
            self.metrics.upsert(
                fund_id=fund.id,
                as_of_date=series[-1][0],
                history_start_date=series[0][0],
                history_end_date=series[-1][0],
                data_points=len(series),
                methodology_version=METHODOLOGY_VERSION,
                metrics=payload,
            )
            computed += 1
        self.db.commit()
        logger.info("metrics refreshed", extra={"extra_fields": {"computed": computed, "insufficient": insufficient}})
        return {"funds_checked": len(funds), "computed": computed, "insufficient": insufficient}

    def summarize_for_ai(self, fund: MutualFund, payload: dict[str, Any]) -> dict[str, Any]:
        """Compact, verified metric summary handed to the LLM (no raw NAV data)."""
        windows: dict[str, Any] = {}
        for name, window in (payload.get("windows") or {}).items():
            if not isinstance(window, dict):
                continue
            entry: dict[str, Any] = {"status": window.get("status")}
            if window.get("status") != "insufficient_data":
                for key in ("cagr", "volatility", "sharpe", "max_drawdown"):
                    metric = window.get(key)
                    if isinstance(metric, dict) and metric.get("status") == "ok":
                        if key == "cagr":
                            entry["cagr"] = metric.get("value")
                        elif key == "volatility":
                            entry["annualized_volatility"] = metric.get("value")
                        elif key == "sharpe":
                            entry["sharpe_ratio"] = metric.get("value")
                        elif key == "max_drawdown":
                            entry["max_drawdown"] = metric.get("value")
                            entry["max_drawdown_peak_date"] = metric.get("peak_date")
                            entry["max_drawdown_trough_date"] = metric.get("trough_date")
                    elif isinstance(metric, dict):
                        entry[key] = {"status": metric.get("status"), "reason": metric.get("reason")}
                if window.get("start_date"):
                    entry["window_start"] = window.get("start_date")
                    entry["window_end"] = window.get("end_date")
            else:
                entry["reason"] = window.get("reason") or "insufficient history"
            windows[name] = entry
        period_returns = {}
        for label, item in (payload.get("period_returns") or {}).items():
            period_returns[label] = (
                {"return": item.get("value"), "annualized": item.get("annualized")}
                if isinstance(item, dict) and item.get("status") == "ok"
                else {"status": "insufficient_data"}
            )
        rolling = {}
        for label, item in (payload.get("rolling_returns") or {}).items():
            if isinstance(item, dict) and item.get("status") == "ok":
                rolling[label] = {
                    "observations": item.get("observations"),
                    "min": item.get("min"),
                    "median": item.get("median"),
                    "max": item.get("max"),
                    "pct_positive": item.get("pct_positive"),
                    "mean": item.get("mean"),
                }
            else:
                rolling[label] = {"status": "insufficient_data"}
        return {
            "fund_id": str(fund.id),
            "scheme_code": fund.scheme_code,
            "scheme_name": fund.scheme_name,
            "amc_name": fund.amc_name,
            "category": fund.category,
            "plan": fund.plan,
            "option": fund.option,
            "as_of_date": payload.get("as_of_date"),
            "history_start_date": payload.get("history_start_date"),
            "history_end_date": payload.get("history_end_date"),
            "data_points": payload.get("data_points"),
            "period_returns": period_returns,
            "windows": windows,
            "rolling_returns": rolling,
            "units": "decimal fractions (0.10 = 10%)",
            "risk_free_rate_annual": (payload.get("methodology") or {}).get("risk_free_rate_annual"),
        }
