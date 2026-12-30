"""Curated analytics watchlist selection.

AMFI publishes a NAV history for ~15,000 schemes; downloading the full 5-year
history for every scheme is unnecessarily heavy for an educational analytics
app.  FundLens therefore:

  1. Imports the complete latest-NAV master (all schemes) so search works across
     every Indian mutual fund.
  2. Ingests 5-year historical NAV only for a curated, diversified watchlist of
     Direct-plan Growth schemes across major AMCs and categories.

Watchlist membership is derived deterministically from the AMFI master data
(AMC id + plan + option + category bucket), so it can be refreshed any time.
"""

from __future__ import annotations

import re
from typing import Any

# AMFI portal AMC ids (the `mf` query parameter of the NAV history report).
# Discovered by probing the public download form; documented in docs/database.md.
AMC_IDS: dict[str, int] = {
    "Aditya Birla Sun Life Mutual Fund": 3,
    "Baroda BNP Paribas Mutual Fund": 4,
    "DSP Mutual Fund": 6,
    "HDFC Mutual Fund": 9,
    "quant Mutual Fund": 13,
    "Kotak Mahindra Mutual Fund": 17,
    "LIC Mutual Fund": 18,
    "ICICI Prudential Mutual Fund": 20,
    "Nippon India Mutual Fund": 21,
    "SBI Mutual Fund": 22,
    "Tata Mutual Fund": 25,
    "Franklin Templeton Mutual Fund": 27,
    "UTI Mutual Fund": 28,
    "Canara Robeco Mutual Fund": 32,
    "Sundaram Mutual Fund": 33,
    "HSBC Mutual Fund": 37,
    "Invesco Mutual Fund": 42,
    "Mirae Asset Mutual Fund": 45,
    "Edelweiss Mutual Fund": 47,
    "Bandhan Mutual Fund": 48,
    "Axis Mutual Fund": 53,
    "Navi Mutual Fund": 54,
    "Motilal Oswal Mutual Fund": 55,
    "PGIM India Mutual Fund": 58,
}

# Default set ingested by `scripts/ingest_nav.py` (large, well-known AMCs).
DEFAULT_AMC_NAMES: list[str] = [
    "Aditya Birla Sun Life Mutual Fund",
    "HDFC Mutual Fund",
    "ICICI Prudential Mutual Fund",
    "Nippon India Mutual Fund",
    "SBI Mutual Fund",
    "Axis Mutual Fund",
]

# Ordered buckets: first match wins. Each bucket contributes at most one fund per AMC.
CATEGORY_BUCKETS: list[tuple[str, list[str]]] = [
    ("large_mid_cap", ["large & mid cap", "large and mid cap"]),
    ("large_cap", ["large cap fund", "large cap"]),
    ("mid_cap", ["mid cap fund", "mid cap"]),
    ("small_cap", ["small cap fund", "small cap"]),
    ("flexi_cap", ["flexi cap"]),
    ("multi_cap", ["multi cap"]),
    ("elss", ["elss", "tax saver", "tax saving"]),
    ("index", ["index funds", "index fund"]),
    ("hybrid", ["balanced advantage", "dynamic asset allocation", "aggressive hybrid", "equity savings"]),
    ("debt", ["corporate bond", "short duration", "banking and psu", "gilt fund"]),
]

# Broad-market index funds only (sectoral/thematic/overseas index funds excluded).
_INDEX_ALLOW = re.compile(
    r"(nifty\s*50\s*index|nifty\s+next\s*50|nifty\s*100|bse\s*sensex|sensex\s*index|nifty\s*midcap\s*150|nifty\s*smallcap\s*250|nifty\s*500|nifty\s*total\s*market)",
    re.IGNORECASE,
)
_INDEX_DENY = re.compile(
    r"(etf|fund of fund|fof|overseas|international|nasdaq|s&p\s*500|hang\s*seng|japan|china|emerging|equal\s*weight|alpha|momentum|low\s*volatility|quality|value|dividend|consumption|infrastructure|manufacturing|defence|auto|bank|it\b|pharma|healthcare|metal|energy|psu|realty|transport|tourism|capital\s*markets|financial\s*services|fmcg|media|power|utilities|ev\b|new\s*energy)",
    re.IGNORECASE,
)
_DEBT_DENY = re.compile(r"(fmp|fixed\s*maturity|fixed\s*term|interval|annual|children|retirement)", re.IGNORECASE)
_EQUITY_DENY = re.compile(r"(idcw|dividend\s*payout|bonus|etf|fund of fund|fof|overseas|international|sectoral|thematic|psu|defence|auto|pharma|healthcare|banking|it\b|tech|infra|metal|energy|realty|consumption|fmcg|media|tourism|transport|manufacturing)", re.IGNORECASE)
_HYBRID_DENY = re.compile(r"(arbitrage|multi\s*asset|conservative|payout|idcw)", re.IGNORECASE)

BUCKET_LABELS: dict[str, str] = {
    "large_mid_cap": "Large & Mid Cap",
    "large_cap": "Large Cap",
    "mid_cap": "Mid Cap",
    "small_cap": "Small Cap",
    "flexi_cap": "Flexi Cap",
    "multi_cap": "Multi Cap",
    "elss": "ELSS",
    "index": "Index",
    "hybrid": "Hybrid",
    "debt": "Debt",
}


def bucket_for(category: str | None, scheme_name: str) -> str | None:
    """Return the watchlist bucket a scheme belongs to, or None if excluded."""
    if not category:
        return None
    lowered = category.lower()
    name = scheme_name or ""
    if "sectoral" in lowered or "thematic" in lowered or "etf" in lowered or "fund of funds" in lowered:
        return None
    for bucket, keywords in CATEGORY_BUCKETS:
        if any(keyword in lowered for keyword in keywords):
            if bucket == "index":
                if not _INDEX_ALLOW.search(name) or _INDEX_DENY.search(name):
                    return None
                return bucket
            if bucket == "debt":
                if _DEBT_DENY.search(name):
                    return None
                return bucket
            if bucket == "hybrid":
                if _HYBRID_DENY.search(name):
                    return None
                return bucket
            if _EQUITY_DENY.search(name):
                return None
            return bucket
    return None


def select_watchlist(
    master_records: list[dict[str, Any]],
    *,
    amc_names: list[str] | None = None,
    max_per_bucket: int = 1,
) -> list[dict[str, Any]]:
    """Select the curated watchlist from parsed NAVAll records.

    Returns records annotated with ``watchlist_bucket``. Selection is
    deterministic: for each AMC and bucket, eligible Direct+Growth schemes are
    sorted by scheme code (oldest schemes first) and the first N are kept.
    """
    selected_amcs = {name.lower() for name in (amc_names or DEFAULT_AMC_NAMES)}
    candidates: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for record in master_records:
        amc = (record.get("amc_name") or "").strip()
        if amc.lower() not in selected_amcs:
            continue
        if record.get("plan") != "Direct" or not record.get("is_growth"):
            continue
        bucket = bucket_for(record.get("category"), record.get("scheme_name") or "")
        if bucket is None:
            continue
        candidates.setdefault((amc, bucket), []).append(record)

    selected: list[dict[str, Any]] = []
    for key in sorted(candidates, key=lambda k: (k[0], [b for b, _ in CATEGORY_BUCKETS].index(k[1]) if k[1] in [b for b, _ in CATEGORY_BUCKETS] else 99)):
        rows = sorted(candidates[key], key=lambda r: r["scheme_code"])
        for record in rows[:max_per_bucket]:
            selected.append({**record, "watchlist_bucket": key[1]})

    # Guard against duplicate scheme codes across AMCs (should not happen).
    deduped: dict[int, dict[str, Any]] = {}
    for record in selected:
        deduped.setdefault(record["scheme_code"], record)
    return sorted(deduped.values(), key=lambda r: (r["amc_name"] or "", r["scheme_code"]))
