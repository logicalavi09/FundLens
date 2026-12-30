"""Parsing and cleaning of AMFI NAV payloads.

Two record formats are supported:

* NAVAll.txt / master snapshot – 8 or 6 columns, latest NAV per scheme, grouped
  by scheme-type sections (e.g. ``Equity Scheme - Large Cap Fund``) with
  AMC name lines between groups.
* Historical NAV report – 8 columns, one row per scheme per date.

Cleaning rules:
  * scheme codes must be positive integers
  * NAV must be a finite positive number
  * dates must be valid and not in the future
  * duplicate (scheme_code, nav_date) rows keep the last occurrence
  * plan/option labels are normalised; Growth vs IDCW is derived explicitly
  * state names, AMC names and category labels are whitespace-normalised
"""

from __future__ import annotations

import csv
import io
import math
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

_SECTION_RE = re.compile(r"^(Open Ended|Close Ended|Interval Fund)\s+Schemes\s*\(\s*(.+?)\s*\)\s*$", re.IGNORECASE)
_DASHES = "\u2013\u2014\u2012"


@dataclass
class ParseStats:
    total_lines: int = 0
    rows_seen: int = 0
    rows_parsed: int = 0
    invalid_rows: int = 0
    invalid_examples: list[str] = field(default_factory=list)
    duplicates_removed: int = 0
    date_min: str | None = None
    date_max: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "total_lines": self.total_lines,
            "rows_seen": self.rows_seen,
            "rows_parsed": self.rows_parsed,
            "invalid_rows": self.invalid_rows,
            "duplicates_removed": self.duplicates_removed,
            "date_min": self.date_min,
            "date_max": self.date_max,
            "invalid_examples": self.invalid_examples[:5],
        }


@dataclass
class CleanResult:
    records: list[dict[str, Any]]
    stats: ParseStats


# --------------------------------------------------------------------------- #
# Normalisation helpers
# --------------------------------------------------------------------------- #
def normalize_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).replace("\u00a0", " ").strip()
    text = re.sub(r"\s+", " ", text)
    return text or None


def normalize_plan(plan: str | None, scheme_name: str | None = None) -> str | None:
    raw = normalize_text(plan) or ""
    lowered = raw.lower()
    if not raw and scheme_name:
        name = scheme_name.lower()
        if "direct" in name:
            lowered = "direct plan"
        elif "regular" in name:
            lowered = "regular plan"
    if "direct" in lowered:
        return "Direct"
    if "regular" in lowered:
        return "Regular"
    return normalize_text(plan)


def normalize_option(option: str | None, scheme_name: str | None = None) -> str | None:
    raw = normalize_text(option) or ""
    lowered = raw.lower()
    if not raw and scheme_name:
        lowered = scheme_name.lower()
    if "idcw" in lowered or "dividend" in lowered:
        if "reinvest" in lowered:
            return "IDCW Reinvestment"
        if "payout" in lowered:
            return "IDCW Payout"
        return "IDCW"
    if "bonus" in lowered:
        return "Bonus"
    if "growth" in lowered:
        return "Growth"
    return normalize_text(option)


def is_growth_option(option: str | None, plan: str | None = None, scheme_name: str | None = None) -> bool:
    normalized = normalize_option(option, scheme_name)
    if normalized is None:
        return False
    lowered = normalized.lower()
    return "growth" in lowered and "idcw" not in lowered and "dividend" not in lowered


def normalize_category(section: str | None) -> str | None:
    """Convert an AMFI section label into a concise category name."""
    text = normalize_text(section)
    if not text:
        return None
    for dash in _DASHES:
        text = text.replace(dash, "-")
    lowered = text.lower()
    if lowered in {"elss"}:
        return "ELSS"
    if lowered in {"gilt"}:
        return "Gilt Fund"
    if lowered in {"growth", "income"}:
        return "Other"
    if " - " in text:
        prefix, tail = text.split(" - ", 1)
        tail = normalize_text(tail) or text
        low_prefix, low_tail = prefix.lower(), tail.lower()
        if low_prefix.startswith("index funds"):
            return f"Index Funds ({low_prefix.split('-')[-1].strip().title()})"
        if low_prefix.startswith("exchange traded funds"):
            return tail
        if low_prefix.startswith("fund of funds"):
            return "Fund of Funds (Domestic)"
        if "children" in low_tail:
            return "Children's Fund"
        return tail
    return text


def clean_scheme_name(name: str | None) -> str | None:
    text = normalize_text(name)
    if not text:
        return None
    for dash in _DASHES:
        text = text.replace(dash, "-")
    return text


def derive_fund_name(scheme_name: str | None, plan: str | None = None, option: str | None = None) -> str | None:
    """Remove trailing plan/option suffixes when they are embedded in the name."""
    text = clean_scheme_name(scheme_name)
    if not text:
        return None
    suffix_patterns = [
        r"\s*-\s*direct plan\s*-?\s*(growth|idcw.*|dividend.*|bonus)?\s*$",
        r"\s*-\s*regular plan\s*-?\s*(growth|idcw.*|dividend.*|bonus)?\s*$",
        r"\s*-\s*(growth option|growth|idcw.*|dividend.*|bonus)\s*$",
    ]
    for pattern in suffix_patterns:
        text = re.sub(pattern, "", text, flags=re.IGNORECASE).strip()
    text = re.sub(r"\s*-\s*$", "", text).strip()
    return text or clean_scheme_name(scheme_name)


def parse_amfi_date(value: str | None) -> date | None:
    text = normalize_text(value)
    if not text:
        return None
    for fmt in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_nav_value(value: Any) -> float | None:
    try:
        number = float(str(value).strip().replace(",", ""))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number) or number <= 0:
        return None
    return number


def _header_index(header_line: str) -> dict[str, int]:
    columns = [normalize_text(c) or "" for c in header_line.split(";")]
    mapping: dict[str, int] = {}
    for index, column in enumerate(columns):
        lowered = column.lower()
        if lowered == "scheme code":
            mapping["scheme_code"] = index
        elif lowered == "scheme name":
            mapping["scheme_name"] = index
        elif lowered == "plan":
            mapping["plan"] = index
        elif lowered == "option":
            mapping["option"] = index
        elif lowered.startswith("isin div payout") or lowered.startswith("isin div payout/ isin growth"):
            mapping["isin_growth"] = index
        elif lowered.startswith("isin div reinvestment") or lowered == "isin reinvestment":
            mapping["isin_reinvestment"] = index
        elif lowered.startswith("net asset value"):
            mapping["nav"] = index
        elif lowered == "date":
            mapping["date"] = index
    return mapping


def _is_amc_line(line: str) -> bool:
    lowered = line.lower()
    return "mutual fund" in lowered or lowered.endswith(" amc")


def _clean_isin(value: str | None) -> str | None:
    text = normalize_text(value)
    if not text or text == "-":
        return None
    return text.upper()


def _record_from_row(
    columns: list[str],
    mapping: dict[str, int],
    *,
    amc_name: str | None,
    category: str | None,
    scheme_type: str | None,
    today: date,
) -> tuple[dict[str, Any] | None, str | None]:
    def get(key: str) -> str | None:
        idx = mapping.get(key)
        if idx is None or idx >= len(columns):
            return None
        return columns[idx]

    scheme_code_raw = normalize_text(get("scheme_code"))
    try:
        scheme_code = int(str(scheme_code_raw))
    except (TypeError, ValueError):
        return None, "invalid scheme code"
    if scheme_code <= 0:
        return None, "non-positive scheme code"

    scheme_name = clean_scheme_name(get("scheme_name"))
    if not scheme_name:
        return None, "missing scheme name"

    nav = parse_nav_value(get("nav"))
    if nav is None:
        return None, "invalid NAV value"
    nav_date = parse_amfi_date(get("date"))
    if nav_date is None:
        return None, "invalid date"
    if nav_date > today:
        return None, "future-dated record"

    plan = normalize_plan(get("plan"), scheme_name)
    option = normalize_option(get("option"), scheme_name)
    return (
        {
            "scheme_code": scheme_code,
            "scheme_name": scheme_name,
            "fund_name": derive_fund_name(scheme_name, plan, option),
            "amc_name": normalize_text(amc_name),
            "category": category,
            "scheme_type": scheme_type,
            "plan": plan,
            "option": option,
            "is_growth": is_growth_option(option or scheme_name, plan, scheme_name),
            "isin_growth": _clean_isin(get("isin_growth")),
            "isin_reinvestment": _clean_isin(get("isin_reinvestment")),
            "nav": nav,
            "nav_date": nav_date,
        },
        None,
    )


def _parse_payload(text: str, *, include_context: bool) -> CleanResult:
    today = date.today()
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    stats = ParseStats(total_lines=len(lines))
    mapping: dict[str, int] | None = None
    current_section: str | None = None
    current_type: str | None = None
    current_amc: str | None = None
    category: str | None = None
    raw_records: list[dict[str, Any]] = []

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("Scheme Code;"):
            mapping = _header_index(line)
            continue
        section_match = _SECTION_RE.match(line)
        if section_match:
            current_type = section_match.group(1).title()
            current_section = section_match.group(2)
            category = normalize_category(current_section)
            current_amc = None
            continue
        if ";" not in line:
            if _is_amc_line(line):
                current_amc = normalize_text(line)
            continue
        if mapping is None:
            mapping = {"scheme_code": 0, "scheme_name": 1, "isin_growth": 2, "isin_reinvestment": 3, "nav": 4, "date": 5}
        stats.rows_seen += 1
        columns = [c.strip() for c in line.split(";")]
        record, error = _record_from_row(
            columns,
            mapping,
            amc_name=current_amc,
            category=category,
            scheme_type=current_type,
            today=today,
        )
        if record is None:
            stats.invalid_rows += 1
            if len(stats.invalid_examples) < 5:
                stats.invalid_examples.append(f"{error}: {line[:120]}")
            continue
        if not include_context:
            for key in ("amc_name", "category", "scheme_type", "fund_name", "plan", "option", "is_growth", "isin_growth", "isin_reinvestment"):
                record.pop(key, None)
        raw_records.append(record)

    cleaned, duplicates = dedupe_records(raw_records, key=lambda r: (r["scheme_code"], r["nav_date"]))
    stats.rows_parsed = len(cleaned)
    stats.duplicates_removed = duplicates
    if cleaned:
        dates = [r["nav_date"] for r in cleaned]
        stats.date_min = min(dates).isoformat()
        stats.date_max = max(dates).isoformat()
    return CleanResult(records=cleaned, stats=stats)


def parse_nav_all(text: str) -> CleanResult:
    """Parse NAVAll.txt (master snapshot with AMC and category context)."""
    return _parse_payload(text, include_context=True)


def parse_history(text: str) -> CleanResult:
    """Parse the AMFI historical NAV report (per-scheme rows per date)."""
    return _parse_payload(text, include_context=False)


def dedupe_records(records: list[dict[str, Any]], key) -> tuple[list[dict[str, Any]], int]:
    """De-duplicate keeping the LAST occurrence of each key (stable order)."""
    seen: dict[Any, int] = {}
    for index, record in enumerate(records):
        seen[key(record)] = index
    kept = [record for index, record in enumerate(records) if seen[key(record)] == index]
    return kept, len(records) - len(kept)


def parse_csv_text(text: str, *, assume_master: bool | None = None) -> CleanResult:
    """CSV import fallback.

    Accepts (in order of preference):
      1. AMFI NAVAll / historical report format (semicolon separated)
      2. simple 3-column CSV: scheme_code,date,nav
    """
    stripped = text.lstrip("\ufeff \t\r\n")
    first_line = stripped.split("\n", 1)[0]
    if ";" in first_line and "scheme code" in first_line.lower():
        if assume_master is True:
            return parse_nav_all(text)
        return parse_history(text)
    if "," in first_line and "scheme_code" in first_line.lower().replace(" ", "_"):
        return _parse_simple_csv(text)
    if assume_master:
        return parse_nav_all(text)
    if any(keyword in text[:4000] for keyword in ("Open Ended Schemes", "Close Ended Schemes", "Interval Fund Schemes")):
        return parse_nav_all(text)
    return parse_history(text)


def _parse_simple_csv(text: str) -> CleanResult:
    today = date.today()
    stats = ParseStats()
    raw: list[dict[str, Any]] = []
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if not reader.fieldnames:
        return CleanResult(records=[], stats=stats)
    headers = {h.strip().lower(): h for h in reader.fieldnames}

    def col(*names: str) -> str | None:
        for name in names:
            if name in headers:
                return headers[name]
        return None

    code_col = col("scheme_code", "scheme code", "code")
    date_col = col("date", "nav_date", "nav date")
    nav_col = col("nav", "net_asset_value", "net asset value")
    for row in reader:
        stats.rows_seen += 1
        if not code_col or not date_col or not nav_col:
            stats.invalid_rows += 1
            continue
        try:
            code = int(str(row[code_col]).strip())
        except (TypeError, ValueError):
            stats.invalid_rows += 1
            continue
        nav = parse_nav_value(row[nav_col])
        nav_date = parse_amfi_date(row[date_col])
        if code <= 0 or nav is None or nav_date is None or nav_date > today:
            stats.invalid_rows += 1
            continue
        raw.append({"scheme_code": code, "nav_date": nav_date, "nav": nav})
    cleaned, duplicates = dedupe_records(raw, key=lambda r: (r["scheme_code"], r["nav_date"]))
    stats.rows_parsed = len(cleaned)
    stats.duplicates_removed = duplicates
    if cleaned:
        dates = [r["nav_date"] for r in cleaned]
        stats.date_min = min(dates).isoformat()
        stats.date_max = max(dates).isoformat()
    return CleanResult(records=cleaned, stats=stats)
