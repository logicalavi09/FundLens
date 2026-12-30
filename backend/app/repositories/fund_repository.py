"""Data access for mutual funds, NAV history and computed metrics."""

from __future__ import annotations

import math
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import Select, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models.fund import FundMetrics, MutualFund, NavHistory


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class FundRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, fund_id: uuid.UUID) -> MutualFund | None:
        return self.db.get(MutualFund, fund_id)

    def get_by_scheme_code(self, scheme_code: int) -> MutualFund | None:
        return self.db.scalar(select(MutualFund).where(MutualFund.scheme_code == scheme_code))

    def get_many(self, fund_ids: list[uuid.UUID]) -> list[MutualFund]:
        if not fund_ids:
            return []
        rows = self.db.scalars(select(MutualFund).where(MutualFund.id.in_(fund_ids))).all()
        by_id = {row.id: row for row in rows}
        return [by_id[fid] for fid in fund_ids if fid in by_id]

    def _apply_filters(
        self,
        stmt: Select,
        *,
        search: str | None = None,
        category: str | None = None,
        amc: str | None = None,
        plan: str | None = None,
        has_history: bool | None = None,
    ) -> Select:
        if search:
            term = f"%{_escape_like(search.strip())}%"
            conditions = [
                MutualFund.scheme_name.ilike(term, escape="\\"),
                MutualFund.fund_name.ilike(term, escape="\\"),
                MutualFund.amc_name.ilike(term, escape="\\"),
            ]
            if search.strip().isdigit():
                conditions.append(MutualFund.scheme_code == int(search.strip()))
            stmt = stmt.where(or_(*conditions))
        if category:
            stmt = stmt.where(MutualFund.category == category)
        if amc:
            stmt = stmt.where(MutualFund.amc_name == amc)
        if plan:
            stmt = stmt.where(MutualFund.plan == plan)
        if has_history is True:
            stmt = stmt.where(MutualFund.nav_points > 0)
        elif has_history is False:
            stmt = stmt.where(MutualFund.nav_points == 0)
        return stmt

    def list(
        self,
        *,
        search: str | None = None,
        category: str | None = None,
        amc: str | None = None,
        plan: str | None = None,
        has_history: bool | None = None,
        sort: str = "name",
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[MutualFund], int]:
        filters = dict(search=search, category=category, amc=amc, plan=plan, has_history=has_history)
        count_stmt = self._apply_filters(select(func.count()).select_from(MutualFund), **filters)
        total = int(self.db.scalar(count_stmt) or 0)

        stmt = self._apply_filters(select(MutualFund), **filters)
        if sort == "name_desc":
            stmt = stmt.order_by(MutualFund.scheme_name.desc())
        elif sort == "nav_points":
            stmt = stmt.order_by(MutualFund.nav_points.desc(), MutualFund.scheme_name.asc())
        elif sort == "latest_nav_date":
            stmt = stmt.order_by(MutualFund.latest_nav_date.desc().nullslast(), MutualFund.scheme_name.asc())
        else:
            stmt = stmt.order_by(MutualFund.scheme_name.asc())
        stmt = stmt.offset((page - 1) * page_size).limit(page_size)
        return list(self.db.scalars(stmt).all()), total

    def facets(self) -> dict[str, list[str]]:
        categories = self.db.scalars(
            select(MutualFund.category).where(MutualFund.category.is_not(None)).distinct().order_by(MutualFund.category)
        ).all()
        amcs = self.db.scalars(
            select(MutualFund.amc_name).where(MutualFund.amc_name.is_not(None)).distinct().order_by(MutualFund.amc_name)
        ).all()
        plans = self.db.scalars(
            select(MutualFund.plan).where(MutualFund.plan.is_not(None)).distinct().order_by(MutualFund.plan)
        ).all()
        return {"categories": list(categories), "amcs": list(amcs), "plans": list(plans)}

    def stats(self) -> dict:
        total = int(self.db.scalar(select(func.count()).select_from(MutualFund)) or 0)
        with_history = int(self.db.scalar(select(func.count()).select_from(MutualFund).where(MutualFund.nav_points > 0)) or 0)
        nav_rows = int(self.db.scalar(select(func.count()).select_from(NavHistory)) or 0)
        latest_date = self.db.scalar(select(func.max(NavHistory.nav_date)))
        return {
            "total_funds": total,
            "funds_with_history": with_history,
            "nav_observations": nav_rows,
            "latest_nav_date": latest_date.isoformat() if latest_date else None,
        }

    def funds_with_history(self, *, amc_names: list[str] | None = None) -> list[MutualFund]:
        stmt = select(MutualFund).where(MutualFund.nav_points > 0)
        if amc_names:
            stmt = stmt.where(MutualFund.amc_name.in_(amc_names))
        return list(self.db.scalars(stmt.order_by(MutualFund.scheme_code)).all())


class NavRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_series(
        self, fund_id: uuid.UUID, *, start_date: date | None = None, end_date: date | None = None
    ) -> list[tuple[date, float]]:
        stmt = select(NavHistory.nav_date, NavHistory.nav).where(NavHistory.fund_id == fund_id)
        if start_date:
            stmt = stmt.where(NavHistory.nav_date >= start_date)
        if end_date:
            stmt = stmt.where(NavHistory.nav_date <= end_date)
        stmt = stmt.order_by(NavHistory.nav_date.asc())
        rows = self.db.execute(stmt).all()
        return [(row[0], float(row[1])) for row in rows]

    def count(self, fund_id: uuid.UUID) -> int:
        return int(self.db.scalar(select(func.count()).select_from(NavHistory).where(NavHistory.fund_id == fund_id)) or 0)

    def latest(self, fund_id: uuid.UUID) -> tuple[date, float] | None:
        row = self.db.execute(
            select(NavHistory.nav_date, NavHistory.nav)
            .where(NavHistory.fund_id == fund_id)
            .order_by(NavHistory.nav_date.desc())
            .limit(1)
        ).first()
        return (row[0], float(row[1])) if row else None


class MetricsRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, fund_id: uuid.UUID) -> FundMetrics | None:
        return self.db.scalar(select(FundMetrics).where(FundMetrics.fund_id == fund_id))

    def get_many(self, fund_ids: list[uuid.UUID]) -> dict[uuid.UUID, FundMetrics]:
        if not fund_ids:
            return {}
        rows = self.db.scalars(select(FundMetrics).where(FundMetrics.fund_id.in_(fund_ids))).all()
        return {row.fund_id: row for row in rows}

    def upsert(
        self,
        *,
        fund_id: uuid.UUID,
        as_of_date: date,
        history_start_date: date,
        history_end_date: date,
        data_points: int,
        methodology_version: str,
        metrics: dict,
    ) -> FundMetrics:
        now = datetime.now(timezone.utc)
        stmt = (
            pg_insert(FundMetrics)
            .values(
                fund_id=fund_id,
                as_of_date=as_of_date,
                history_start_date=history_start_date,
                history_end_date=history_end_date,
                data_points=data_points,
                methodology_version=methodology_version,
                metrics=metrics,
                computed_at=now,
                updated_at=now,
            )
            .on_conflict_do_update(
                index_elements=[FundMetrics.fund_id],
                set_={
                    "as_of_date": as_of_date,
                    "history_start_date": history_start_date,
                    "history_end_date": history_end_date,
                    "data_points": data_points,
                    "methodology_version": methodology_version,
                    "metrics": metrics,
                    "computed_at": now,
                    "updated_at": now,
                },
            )
            .returning(FundMetrics.id)
        )
        self.db.execute(stmt)
        self.db.flush()
        return self.db.scalar(select(FundMetrics).where(FundMetrics.fund_id == fund_id))

    def delete(self, fund_id: uuid.UUID) -> None:
        row = self.get(fund_id)
        if row:
            self.db.delete(row)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def safe_float(value) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None
