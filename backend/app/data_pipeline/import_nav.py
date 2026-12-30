"""NAV ingestion orchestrator and CLI.

Usage examples (run from the `backend/` directory):

    python -m app.data_pipeline.import_nav --mode all --lookback-years 5
    python -m app.data_pipeline.import_nav --mode history --incremental-days 15
    python -m app.data_pipeline.import_nav --mode all --amcs "HDFC Mutual Fund" --limit-funds 5
    python -m app.data_pipeline.import_nav --mode csv --csv path/to/amfi_history.csv

The pipeline downloads real NAV data from AMFI, validates/cleans it, upserts it
idempotently (duplicates are impossible thanks to the (fund_id, nav_date)
unique constraint), logs an ingestion run and refreshes computed metrics.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.data_pipeline.clean_nav import parse_csv_text, parse_history, parse_nav_all
from app.data_pipeline.fetch_nav import AMFIFetchError, fetch_history, fetch_nav_all, iter_date_chunks
from app.data_pipeline.watchlist import AMC_IDS, DEFAULT_AMC_NAMES, select_watchlist
from app.models.comparison import IngestionRun
from app.models.fund import MutualFund
from app.services.metrics_service import MetricsService
from app.services.nav_service import upsert_history, upsert_master

logger = get_logger(__name__)


def _subtract_years(value: date, years: int) -> date:
    try:
        return value.replace(year=value.year - years)
    except ValueError:  # 29 February -> 28 February
        return value.replace(year=value.year - years, day=28)


def _watchlist_candidates(db: Session, amc_names: list[str]) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(MutualFund).where(MutualFund.amc_name.in_(amc_names)).order_by(MutualFund.scheme_code)
    ).all()
    return [
        {
            "scheme_code": row.scheme_code,
            "scheme_name": row.scheme_name,
            "amc_name": row.amc_name,
            "category": row.category,
            "plan": row.plan,
            "option": row.option,
            "is_growth": row.is_growth,
        }
        for row in rows
    ]


def ingest_master(db: Session, *, source: str = "AMFI", log: Callable[[str], None] = print) -> dict[str, Any]:
    """Download NAVAll.txt and upsert every scheme into mutual_funds."""
    text, fetch_stats = fetch_nav_all()
    parsed = parse_nav_all(text)
    summary = upsert_master(db, parsed.records, source=source)
    db.commit()
    result = {
        "bytes_received": fetch_stats.bytes_received,
        "parse": parsed.stats.as_dict(),
        "import": summary.as_dict(),
    }
    log(
        f"master: parsed {parsed.stats.rows_parsed} schemes "
        f"(invalid {parsed.stats.invalid_rows}), created {summary.funds_created}, updated {summary.funds_updated}"
    )
    return result


def ingest_history(
    db: Session,
    *,
    amc_names: list[str] | None = None,
    from_date: date,
    to_date: date,
    watchlist_codes: set[int] | None = None,
    fund_limit: int | None = None,
    delay_seconds: float | None = None,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Download AMFI history for the curated watchlist and upsert it."""
    settings = get_settings()
    amc_names = amc_names or DEFAULT_AMC_NAMES
    delay = settings.amfi_request_delay_seconds if delay_seconds is None else delay_seconds

    watchlist = select_watchlist(_watchlist_candidates(db, amc_names), amc_names=amc_names)
    if watchlist_codes:
        watchlist = [w for w in watchlist if w["scheme_code"] in watchlist_codes]
    if fund_limit:
        watchlist = watchlist[:fund_limit]
    if not watchlist:
        raise RuntimeError(
            "Watchlist is empty. Import the scheme master first (--mode master) or check the AMC names / fund limit."
        )
    codes = {w["scheme_code"] for w in watchlist}
    codes_by_amc: dict[str, set[int]] = {}
    for item in watchlist:
        codes_by_amc.setdefault(item["amc_name"], set()).add(item["scheme_code"])

    chunks_failed = 0
    chunks_fetched = 0
    failures: list[dict[str, Any]] = []
    rows_seen = 0
    inserted = updated = skipped = invalid = 0
    funds_created = 0
    per_amc: dict[str, dict[str, int]] = {}

    for amc_name, amc_id in [(name, AMC_IDS[name]) for name in amc_names if name in AMC_IDS and name in codes_by_amc]:
        amc_codes = codes_by_amc[amc_name]
        amc_rows: list[dict[str, Any]] = []
        chunks = iter_date_chunks(from_date, to_date)
        for chunk_from, chunk_to in chunks:
            try:
                text, _stats = fetch_history(amc_id=amc_id, from_date=chunk_from, to_date=chunk_to)
                parsed = parse_history(text)
                matched = [r for r in parsed.records if r["scheme_code"] in amc_codes]
                amc_rows.extend(matched)
                chunks_fetched += 1
                log(
                    f"{amc_name}: {chunk_from}..{chunk_to} -> {len(matched)} watchlist rows "
                    f"(from {parsed.stats.rows_seen} total, {parsed.stats.invalid_rows} invalid)"
                )
            except AMFIFetchError as exc:
                chunks_failed += 1
                failures.append({"amc": amc_name, "from": chunk_from.isoformat(), "to": chunk_to.isoformat(), "error": str(exc)[:300]})
                log(f"WARN {amc_name}: chunk {chunk_from}..{chunk_to} failed: {exc}")
            time.sleep(delay)

        if amc_rows:
            summary = upsert_history(db, amc_rows, source="AMFI")
            db.commit()
            rows_seen += summary.rows_seen
            inserted += summary.rows_inserted
            updated += summary.rows_updated
            skipped += summary.rows_skipped
            invalid += summary.rows_invalid
            funds_created += summary.funds_created
            per_amc[amc_name] = {
                "funds": summary.funds_touched,
                "inserted": summary.rows_inserted,
                "updated": summary.rows_updated,
                "skipped": summary.rows_skipped,
            }
            log(
                f"{amc_name}: committed {summary.funds_touched} funds, inserted {summary.rows_inserted}, "
                f"updated {summary.rows_updated}, unchanged {summary.rows_skipped}"
            )

    if chunks_fetched == 0:
        status = "failed"
    elif chunks_failed > 0:
        status = "partial"
    else:
        status = "success"

    return {
        "status": status,
        "from_date": from_date.isoformat(),
        "to_date": to_date.isoformat(),
        "watchlist_funds": len(watchlist),
        "chunks_fetched": chunks_fetched,
        "chunks_failed": chunks_failed,
        "rows_seen": rows_seen,
        "rows_inserted": inserted,
        "rows_updated": updated,
        "rows_skipped": skipped,
        "rows_invalid": invalid,
        "funds_created": funds_created,
        "per_amc": per_amc,
        "failures": failures[:20],
    }


def import_csv_content(
    db: Session,
    text: str,
    *,
    source_name: str = "CSV",
    refresh_metrics: bool = True,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """CSV fallback import. Auto-detects AMFI master, AMFI history or simple 3-column CSV."""
    parsed = parse_csv_text(text)
    records = parsed.records
    if not records:
        return {"status": "empty", "parse": parsed.stats.as_dict(), "rows_inserted": 0, "rows_updated": 0, "rows_skipped": 0}
    is_master = any("scheme_name" in r for r in records)
    result: dict[str, Any] = {"parse": parsed.stats.as_dict(), "format": "amfi_master" if is_master else "nav_history"}
    if is_master:
        master_summary = upsert_master(db, records, source=source_name)
        result["master"] = master_summary.as_dict()
        log(f"csv master: created {master_summary.funds_created}, updated {master_summary.funds_updated}")
    history_summary = upsert_history(db, records, source=source_name, create_missing=True)
    db.commit()
    result["history"] = history_summary.as_dict()
    log(f"csv history: inserted {history_summary.rows_inserted}, updated {history_summary.rows_updated}, skipped {history_summary.rows_skipped}")
    if refresh_metrics:
        result["metrics"] = MetricsService(db).refresh_all()
    result["status"] = "success"
    return result


def run_ingestion(
    db: Session,
    *,
    mode: str = "all",
    amc_names: list[str] | None = None,
    lookback_years: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    incremental_days: int | None = None,
    fund_limit: int | None = None,
    refresh_metrics: bool = True,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """Run an ingestion job and record it in ingestion_runs."""
    settings = get_settings()
    amc_names = amc_names or DEFAULT_AMC_NAMES
    to_date = to_date or date.today()
    if incremental_days is not None:
        from_date = to_date - timedelta(days=incremental_days)
        run_mode = "incremental"
    else:
        from_date = from_date or _subtract_years(to_date, lookback_years or settings.history_lookback_years)
        run_mode = "historical"

    run = IngestionRun(source="AMFI", mode=run_mode, status="running", details={"amcs": amc_names})
    db.add(run)
    db.commit()
    db.refresh(run)

    details: dict[str, Any] = {"amcs": amc_names, "from_date": from_date.isoformat(), "to_date": to_date.isoformat()}
    status = "failed"
    try:
        if mode in {"all", "master"}:
            details["master"] = ingest_master(db, log=log)
        if mode in {"all", "history"}:
            details["history"] = ingest_history(
                db,
                amc_names=amc_names,
                from_date=from_date,
                to_date=to_date,
                fund_limit=fund_limit,
                log=log,
            )
            status = details["history"]["status"]
        elif mode == "master":
            status = "success"
        if refresh_metrics:
            details["metrics"] = MetricsService(db).refresh_all()
        if mode == "all" and status == "success" and details.get("history", {}).get("watchlist_funds", 0) == 0:
            status = "partial"
    except Exception as exc:  # noqa: BLE001
        status = "failed"
        details["error"] = str(exc)[:500]
        logger.exception("ingestion run failed")
        log(f"ERROR ingestion failed: {exc}")
    finally:
        run.status = status
        run.finished_at = datetime.now(timezone.utc)
        history = details.get("history") or {}
        run.funds_touched = int(history.get("watchlist_funds", 0))
        run.rows_inserted = int(history.get("rows_inserted", 0))
        run.rows_updated = int(history.get("rows_updated", 0))
        run.rows_skipped = int(history.get("rows_skipped", 0))
        run.details = details
        db.add(run)
        db.commit()

    return {"run_id": str(run.id), "status": status, "mode": run_mode, **details}


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="FundLens AMFI NAV ingestion")
    parser.add_argument("--mode", choices=["all", "master", "history", "csv"], default="all")
    parser.add_argument("--amcs", help="Comma-separated AMC names or numeric AMFI AMC ids")
    parser.add_argument("--lookback-years", type=int, default=None, help="Years of history to download (default 5)")
    parser.add_argument("--from-date", type=str, default=None, help="YYYY-MM-DD")
    parser.add_argument("--to-date", type=str, default=None, help="YYYY-MM-DD")
    parser.add_argument("--incremental-days", type=int, default=None, help="Fetch only the last N days")
    parser.add_argument("--limit-funds", type=int, default=None, help="Limit number of watchlist funds (testing)")
    parser.add_argument("--csv", help="Path to a CSV file (AMFI or simple scheme_code,date,nav format)")
    parser.add_argument("--no-metrics", action="store_true", help="Skip metric recomputation")
    parser.add_argument("--delay", type=float, default=None, help="Delay between AMFI requests in seconds")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    configure_logging()
    args = _parse_args(argv)
    settings = get_settings()
    if args.delay is not None:
        settings.amfi_request_delay_seconds = args.delay

    amc_names: list[str] | None = None
    if args.amcs:
        id_to_name = {str(v): k for k, v in AMC_IDS.items()}
        amc_names = []
        for token in [t.strip() for t in args.amcs.split(",") if t.strip()]:
            amc_names.append(token if token in AMC_IDS else id_to_name.get(token, token))

    from app.core.database import SessionLocal

    db = SessionLocal()
    try:
        if args.mode == "csv":
            if not args.csv:
                print("--csv is required for --mode csv", file=sys.stderr)
                return 2
            with open(args.csv, "r", encoding="utf-8-sig", errors="replace") as handle:
                content = handle.read()
            result = import_csv_content(
                db, content, source_name=f"CSV:{args.csv.split('/')[-1]}", refresh_metrics=not args.no_metrics
            )
            print(json.dumps(result, indent=2, default=str))
            return 0
        result = run_ingestion(
            db,
            mode=args.mode,
            amc_names=amc_names,
            lookback_years=args.lookback_years,
            from_date=date.fromisoformat(args.from_date) if args.from_date else None,
            to_date=date.fromisoformat(args.to_date) if args.to_date else None,
            incremental_days=args.incremental_days,
            fund_limit=args.limit_funds,
            refresh_metrics=not args.no_metrics,
            log=lambda message: print(message, flush=True),
        )
        print(json.dumps(result, indent=2, default=str))
        return 0 if result["status"] in {"success", "partial"} else 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
