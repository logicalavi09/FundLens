"""NAV persistence: idempotent upserts for master data and historical NAV."""

from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from typing import Any, Iterable

from sqlalchemy import case, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.data_pipeline.clean_nav import dedupe_records
from app.data_pipeline.validate_nav import validate_record
from app.models.fund import MutualFund, NavHistory

logger = get_logger(__name__)

BATCH_SIZE = 1000


@dataclass
class ImportSummary:
    rows_seen: int = 0
    rows_valid: int = 0
    rows_invalid: int = 0
    funds_created: int = 0
    funds_updated: int = 0
    rows_inserted: int = 0
    rows_updated: int = 0
    rows_skipped: int = 0
    funds_touched: int = 0
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _chunks(items: list, size: int = BATCH_SIZE) -> Iterable[list]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def upsert_master(db: Session, records: list[dict[str, Any]], *, source: str = "AMFI") -> ImportSummary:
    """Insert/update the scheme master from parsed NAVAll records."""
    summary = ImportSummary()
    summary.rows_seen = len(records)
    valid: list[dict[str, Any]] = []
    for record in records:
        errors = validate_record(record)
        # Master records only need date + nav + scheme code validation; name is checked below.
        if not record.get("scheme_name"):
            errors.append("missing scheme name")
        if errors:
            summary.rows_invalid += 1
            continue
        valid.append(record)
    valid, duplicates = dedupe_records(valid, key=lambda r: r["scheme_code"])
    summary.rows_valid = len(valid)
    summary.rows_invalid += duplicates
    if not valid:
        return summary

    codes = [r["scheme_code"] for r in valid]
    existing_codes = set(db.scalars(select(MutualFund.scheme_code).where(MutualFund.scheme_code.in_(codes))).all())
    summary.funds_created = len([c for c in codes if c not in existing_codes])
    summary.funds_updated = len(codes) - summary.funds_created

    for batch in _chunks(valid):
        values = [
            {
                "scheme_code": r["scheme_code"],
                "scheme_name": r["scheme_name"],
                "fund_name": r.get("fund_name") or r["scheme_name"],
                "amc_name": r.get("amc_name"),
                "category": r.get("category"),
                "scheme_type": r.get("scheme_type"),
                "plan": r.get("plan"),
                "option": r.get("option"),
                "is_growth": bool(r.get("is_growth")),
                "isin_growth": r.get("isin_growth"),
                "isin_reinvestment": r.get("isin_reinvestment"),
                "latest_nav": r["nav"],
                "latest_nav_date": r["nav_date"],
                "data_source": source,
            }
            for r in batch
        ]
        stmt = pg_insert(MutualFund).values(values)
        excluded = stmt.excluded
        stmt = stmt.on_conflict_do_update(
            index_elements=[MutualFund.scheme_code],
            set_={
                "scheme_name": excluded.scheme_name,
                "fund_name": func.coalesce(excluded.fund_name, MutualFund.fund_name),
                "amc_name": func.coalesce(excluded.amc_name, MutualFund.amc_name),
                "category": func.coalesce(excluded.category, MutualFund.category),
                "scheme_type": func.coalesce(excluded.scheme_type, MutualFund.scheme_type),
                "plan": func.coalesce(excluded.plan, MutualFund.plan),
                "option": func.coalesce(excluded.option, MutualFund.option),
                "is_growth": excluded.is_growth,
                "isin_growth": func.coalesce(excluded.isin_growth, MutualFund.isin_growth),
                "isin_reinvestment": func.coalesce(excluded.isin_reinvestment, MutualFund.isin_reinvestment),
                # Never move the latest NAV backwards when an older file is imported.
                "latest_nav": case(
                    (MutualFund.latest_nav_date.is_(None), excluded.latest_nav),
                    (excluded.latest_nav_date >= MutualFund.latest_nav_date, excluded.latest_nav),
                    else_=MutualFund.latest_nav,
                ),
                "latest_nav_date": case(
                    (MutualFund.latest_nav_date.is_(None), excluded.latest_nav_date),
                    (excluded.latest_nav_date >= MutualFund.latest_nav_date, excluded.latest_nav_date),
                    else_=MutualFund.latest_nav_date,
                ),
                "data_source": excluded.data_source,
                "updated_at": func.now(),
            },
        )
        db.execute(stmt)
    db.flush()
    return summary


def _resolve_funds(
    db: Session, records: list[dict[str, Any]], *, create_missing: bool
) -> tuple[dict[int, uuid.UUID], list[dict[str, Any]], int]:
    codes = sorted({r["scheme_code"] for r in records})
    existing = {
        code: fid
        for code, fid in db.execute(
            select(MutualFund.scheme_code, MutualFund.id).where(MutualFund.scheme_code.in_(codes))
        ).all()
    }
    created_records: list[dict[str, Any]] = []
    missing = [code for code in codes if code not in existing]
    if missing and create_missing:
        sample_by_code: dict[int, dict[str, Any]] = {}
        for record in records:
            if record["scheme_code"] in missing and record["scheme_code"] not in sample_by_code:
                sample_by_code[record["scheme_code"]] = record
        for code in missing:
            sample = sample_by_code.get(code, {})
            created_records.append(
                {
                    "scheme_code": code,
                    "scheme_name": sample.get("scheme_name") or f"Scheme {code}",
                    "fund_name": sample.get("fund_name") or sample.get("scheme_name") or f"Scheme {code}",
                    "plan": sample.get("plan"),
                    "option": sample.get("option"),
                    "is_growth": bool(sample.get("is_growth")),
                    "data_source": sample.get("source") or "CSV",
                    "latest_nav": sample["nav"],
                    "latest_nav_date": sample["nav_date"],
                }
            )
        if created_records:
            stmt = pg_insert(MutualFund).values(created_records).on_conflict_do_nothing(index_elements=[MutualFund.scheme_code])
            db.execute(stmt)
            db.flush()
            existing.update(
                {
                    code: fid
                    for code, fid in db.execute(
                        select(MutualFund.scheme_code, MutualFund.id).where(MutualFund.scheme_code.in_(codes))
                    ).all()
                }
            )
    return existing, created_records, len(created_records)


def refresh_fund_history_stats(db: Session, fund_ids: list[uuid.UUID] | None = None) -> int:
    """Recompute history_start/end, nav_points and latest NAV from nav_history."""
    stmt = select(
        NavHistory.fund_id,
        func.min(NavHistory.nav_date),
        func.max(NavHistory.nav_date),
        func.count(),
    ).group_by(NavHistory.fund_id)
    if fund_ids is not None:
        if not fund_ids:
            return 0
        stmt = stmt.where(NavHistory.fund_id.in_(fund_ids))
    rows = db.execute(stmt).all()
    updated = 0
    for fund_id, start_date, end_date, points in rows:
        fund = db.get(MutualFund, fund_id)
        if fund is None:
            continue
        fund.history_start_date = start_date
        fund.history_end_date = end_date
        fund.nav_points = int(points)
        latest = db.execute(
            select(NavHistory.nav_date, NavHistory.nav)
            .where(NavHistory.fund_id == fund_id)
            .order_by(NavHistory.nav_date.desc())
            .limit(1)
        ).first()
        if latest and (fund.latest_nav_date is None or latest[0] >= fund.latest_nav_date):
            fund.latest_nav_date = latest[0]
            fund.latest_nav = latest[1]
        updated += 1
    db.flush()
    return updated


def upsert_history(
    db: Session,
    records: list[dict[str, Any]],
    *,
    source: str = "AMFI",
    create_missing: bool = True,
) -> ImportSummary:
    """Insert/update historical NAV observations idempotently.

    Duplicate (fund, date) rows keep the last value. Unchanged rows are skipped
    so re-running an import does not churn `ingested_at`.
    """
    summary = ImportSummary()
    summary.rows_seen = len(records)
    valid: list[dict[str, Any]] = []
    for record in records:
        enriched = {**record, "source": source}
        errors = validate_record(enriched)
        if errors:
            summary.rows_invalid += 1
            if len(summary.errors) < 10:
                summary.errors.append(f"{record.get('scheme_code')}@{record.get('nav_date')}: {'; '.join(errors)}")
            continue
        valid.append(enriched)
    valid, duplicates = dedupe_records(valid, key=lambda r: (r["scheme_code"], r["nav_date"]))
    summary.rows_valid = len(valid)
    summary.rows_invalid += duplicates
    if not valid:
        return summary

    fund_map, created, created_count = _resolve_funds(db, valid, create_missing=create_missing)
    summary.funds_created = created_count
    summary.funds_touched = len(fund_map)

    by_fund: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    for record in valid:
        fund_id = fund_map.get(record["scheme_code"])
        if fund_id is None:
            summary.rows_invalid += 1
            continue
        by_fund[fund_id].append(record)

    # Fetch existing observations for the affected funds/date range.
    existing: dict[uuid.UUID, dict[date, float]] = {}
    for fund_id, rows in by_fund.items():
        start = min(r["nav_date"] for r in rows)
        end = max(r["nav_date"] for r in rows)
        pairs = db.execute(
            select(NavHistory.nav_date, NavHistory.nav).where(
                NavHistory.fund_id == fund_id,
                NavHistory.nav_date >= start,
                NavHistory.nav_date <= end,
            )
        ).all()
        existing[fund_id] = {d: float(v) for d, v in pairs}

    to_write: list[dict[str, Any]] = []
    for fund_id, rows in by_fund.items():
        current = existing.get(fund_id, {})
        for row in rows:
            previous = current.get(row["nav_date"])
            if previous is None:
                summary.rows_inserted += 1
                to_write.append({"fund_id": fund_id, "nav_date": row["nav_date"], "nav": row["nav"], "source": source})
            elif abs(float(previous) - float(row["nav"])) > 1e-9:
                summary.rows_updated += 1
                to_write.append({"fund_id": fund_id, "nav_date": row["nav_date"], "nav": row["nav"], "source": source})
            else:
                summary.rows_skipped += 1

    for batch in _chunks(to_write):
        stmt = pg_insert(NavHistory).values(batch)
        stmt = stmt.on_conflict_do_update(
            constraint="nav_history_fund_date_unique",
            set_={"nav": stmt.excluded.nav, "source": stmt.excluded.source, "ingested_at": func.now()},
        )
        db.execute(stmt)
    db.flush()
    refresh_fund_history_stats(db, list(by_fund.keys()))
    return summary


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
