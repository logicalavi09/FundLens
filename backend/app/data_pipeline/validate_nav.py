"""Validation helpers for NAV records and series (used by ingestion + API)."""

from __future__ import annotations

import math
from datetime import date
from typing import Any

MAX_SINGLE_DAY_MOVE = 0.50  # flag >50% single-day NAV moves (possible split/merger artefacts)
MAX_NAV_VALUE = 1_000_000.0


def validate_record(record: dict[str, Any], *, today: date | None = None) -> list[str]:
    """Return a list of validation errors for one NAV record (empty = valid)."""
    errors: list[str] = []
    today = today or date.today()
    code = record.get("scheme_code")
    if not isinstance(code, int) or isinstance(code, bool) or code <= 0:
        errors.append("scheme_code must be a positive integer")
    nav = record.get("nav")
    if not isinstance(nav, (int, float)) or isinstance(nav, bool) or not math.isfinite(float(nav)) or float(nav) <= 0:
        errors.append("nav must be a finite positive number")
    elif float(nav) > MAX_NAV_VALUE:
        errors.append("nav exceeds plausible maximum")
    nav_date = record.get("nav_date")
    if not isinstance(nav_date, date):
        errors.append("nav_date must be a date")
    elif nav_date > today:
        errors.append("nav_date cannot be in the future")
    elif nav_date.year < 1993:
        errors.append("nav_date predates Indian mutual fund industry")
    return errors


def validate_series(points: list[tuple[date, float]]) -> dict[str, Any]:
    """Quality report for a NAV time series.

    flags:
      * duplicate_dates / out_of_order – structural problems
      * non_positive_values / non_finite_values – invalid observations
      * large_moves – |daily move| > MAX_SINGLE_DAY_MOVE (possible split artifact)
      * max_gap_days – longest gap between consecutive observations
    """
    errors: list[str] = []
    warnings: list[str] = []
    seen: set[date] = set()
    duplicates = 0
    out_of_order = 0
    non_positive = 0
    non_finite = 0
    large_moves: list[dict[str, Any]] = []
    previous: tuple[date, float] | None = None
    max_gap_days = 0
    max_gap_pair: list[str] | None = None

    for nav_date, nav in points:
        try:
            value = float(nav)
        except (TypeError, ValueError):
            non_finite += 1
            continue
        if not math.isfinite(value):
            non_finite += 1
            continue
        if value <= 0:
            non_positive += 1
            continue
        if nav_date in seen:
            duplicates += 1
            continue
        seen.add(nav_date)
        if previous is not None:
            if nav_date < previous[0]:
                out_of_order += 1
            gap = (nav_date - previous[0]).days
            if gap > max_gap_days:
                max_gap_days = gap
                max_gap_pair = [previous[0].isoformat(), nav_date.isoformat()]
            move = value / previous[1] - 1.0
            if abs(move) > MAX_SINGLE_DAY_MOVE:
                large_moves.append({"date": nav_date.isoformat(), "move": round(move, 4)})
        previous = (nav_date, value)

    if non_positive:
        errors.append(f"{non_positive} non-positive NAV values")
    if non_finite:
        errors.append(f"{non_finite} non-finite NAV values")
    if duplicates:
        warnings.append(f"{duplicates} duplicate dates")
    if out_of_order:
        warnings.append(f"{out_of_order} out-of-order observations")
    if large_moves:
        warnings.append(f"{len(large_moves)} daily moves above {int(MAX_SINGLE_DAY_MOVE * 100)}%")

    return {
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "observations": len(seen),
        "first_date": min(seen).isoformat() if seen else None,
        "last_date": max(seen).isoformat() if seen else None,
        "duplicate_dates": duplicates,
        "large_moves": large_moves[:10],
        "max_gap_days": max_gap_days,
        "max_gap_pair": max_gap_pair,
    }
