"""Unit tests for AMFI NAV parsing, cleaning and validation."""

from __future__ import annotations

from datetime import date, timedelta

from app.data_pipeline.clean_nav import (
    clean_scheme_name,
    dedupe_records,
    derive_fund_name,
    is_growth_option,
    normalize_category,
    normalize_option,
    normalize_plan,
    parse_amfi_date,
    parse_csv_text,
    parse_history,
    parse_nav_all,
    parse_nav_value,
)
from app.data_pipeline.validate_nav import validate_record, validate_series
from app.data_pipeline.watchlist import bucket_for, select_watchlist

NAV_ALL_SAMPLE = """Open Ended Schemes(Equity Scheme - Large Cap Fund)

Aditya Birla Sun Life Mutual Fund
Scheme Code;Scheme Name;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Net Asset Value;Date;Plan;Option
100001;ABSL Direct Growth Fund - Direct Plan - Growth;INF001G01;INF001R01;123.4567;29-Dec-2026;Direct;Growth
100002;ABSL Regular IDCW Fund - Regular Plan - IDCW Payout;INF002G01;-;45.6700;29-Dec-2026;Regular;IDCW Payout
100003;Bad NAV Fund - Direct Plan - Growth;INF003G01;-;0.0000;29-Dec-2026;Direct;Growth
100004;Future Fund - Direct Plan - Growth;INF004G01;-;10.0000;31-Dec-2099;Direct;Growth
100001;Duplicate Row Fund - Direct Plan - Growth;INF001G01;INF001R01;124.0000;29-Dec-2026;Direct;Growth
100005;Garbage Row

Open Ended Schemes(Debt Scheme - Liquid Fund)

HDFC Mutual Fund
Scheme Code;Scheme Name;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Net Asset Value;Date;Plan;Option
200001;HDFC Liquid Fund - Direct Plan - Growth;INF200G01;INF200R01;1,234.5000;29-Dec-2026;Direct;Growth
"""


def test_parse_nav_all_extracts_metadata_and_rejects_invalid_rows() -> None:
    result = parse_nav_all(NAV_ALL_SAMPLE)
    by_code = {r["scheme_code"]: r for r in result.records}
    assert set(by_code) == {100001, 100002, 200001}  # invalid, future-dated and duplicate rows dropped

    first = by_code[100001]
    assert first["scheme_name"] == "Duplicate Row Fund - Direct Plan - Growth"
    assert first["amc_name"] == "Aditya Birla Sun Life Mutual Fund"
    assert first["category"] == "Large Cap Fund"
    assert first["scheme_type"] == "Open Ended"
    assert first["plan"] == "Direct" and first["option"] == "Growth" and first["is_growth"] is True
    assert first["nav"] == 124.0  # dedupe keeps the last occurrence
    assert first["nav_date"] == date(2026, 12, 29)
    assert first["isin_growth"] == "INF001G01" and first["isin_reinvestment"] == "INF001R01"

    regular = by_code[100002]
    assert regular["plan"] == "Regular" and regular["option"] == "IDCW Payout" and regular["is_growth"] is False
    assert regular["isin_reinvestment"] is None
    assert by_code[200001]["nav"] == 1234.5
    assert by_code[200001]["amc_name"] == "HDFC Mutual Fund"
    assert by_code[200001]["category"] == "Liquid Fund"

    stats = result.stats
    assert stats.rows_parsed == 3
    assert stats.invalid_rows == 3  # zero NAV, future date, garbage row
    assert stats.duplicates_removed == 1  # duplicate 100001 kept last occurrence
    assert stats.date_min == "2026-12-29" and stats.date_max == "2026-12-29"
    assert len(stats.invalid_examples) <= 5


def test_parse_history_extracts_series() -> None:
    payload = (
        "Scheme Code;Scheme Name;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Net Asset Value;Repurchase Price;Sale Price;Date\n"
        "100001;Test Fund - Direct Plan - Growth;INF1;INF2;10.5000;;;01-Jan-2026\n"
        "100001;Test Fund - Direct Plan - Growth;INF1;INF2;10.7500;;;02-Jan-2026\n"
        "100002;Debt Fund - Regular Plan - Growth;INF3;;NA;;;02-Jan-2026\n"
    )
    result = parse_history(payload)
    assert len(result.records) == 2
    assert result.records[0] == {
        "scheme_code": 100001,
        "scheme_name": "Test Fund - Direct Plan - Growth",
        "nav": 10.5,
        "nav_date": date(2026, 1, 1),
    }
    assert result.records[1]["nav"] == 10.75 and result.records[1]["nav_date"] == date(2026, 1, 2)
    assert result.stats.rows_parsed == 2 and result.stats.invalid_rows == 1


def test_parse_simple_csv_dedupes_keeping_last() -> None:
    text = "scheme_code,date,nav\n111,2026-01-01,10.0\n111,2026-01-02,10.5\n111,2026-01-02,10.6\n222,01/01/2026,20\n333,2099-01-01,5\nbad,2026-01-01,5\n444,2026-01-01,-3\n"
    result = parse_csv_text(text)
    assert len(result.records) == 3
    by_key = {(r["scheme_code"], r["nav_date"]): r["nav"] for r in result.records}
    assert by_key[(111, date(2026, 1, 2))] == 10.6
    assert by_key[(222, date(2026, 1, 1))] == 20.0
    assert (444, date(2026, 1, 1)) not in by_key
    assert result.stats.duplicates_removed == 1
    assert result.stats.invalid_rows == 3  # future date, non-numeric code, negative NAV


def test_parse_csv_text_detects_amfi_formats() -> None:
    assert parse_csv_text(NAV_ALL_SAMPLE).records[0]["scheme_name"]
    assert parse_csv_text("Scheme Code;Scheme Name;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Net Asset Value;Repurchase Price;Sale Price;Date\n1;X;I;J;10;none;none;01-Jan-2026").stats.rows_parsed == 1
    empty = parse_csv_text("")
    assert empty.records == []


def test_normalization_helpers() -> None:
    assert normalize_plan("Direct Plan") == "Direct"
    assert normalize_plan("Regular") == "Regular"
    assert normalize_plan(None, "XYZ Fund - Direct Plan - Growth") == "Direct"
    assert normalize_plan(None, "XYZ Fund - Regular Plan - Growth") == "Regular"
    assert normalize_plan("Other") == "Other"

    assert normalize_option("IDCW Payout") == "IDCW Payout"
    assert normalize_option("IDCW Reinvestment") == "IDCW Reinvestment"
    assert normalize_option("Dividend") == "IDCW"
    assert normalize_option("Bonus") == "Bonus"
    assert normalize_option("Growth") == "Growth"
    assert normalize_option(None, "Fund - Direct Plan - Growth") == "Growth"
    assert normalize_option(None, "Fund - Direct Plan - IDCW Reinvestment") == "IDCW Reinvestment"

    assert is_growth_option("Growth") is True
    assert is_growth_option("IDCW Payout") is False
    assert is_growth_option(None, None, "Fund - Direct Plan - Growth Option") is True
    assert is_growth_option("") is False

    assert normalize_category("Equity Scheme - Large Cap Fund") == "Large Cap Fund"
    assert normalize_category("ELSS") == "ELSS"
    assert normalize_category("Equity Scheme - ELSS") == "ELSS"
    assert normalize_category("Gilt") == "Gilt Fund"
    assert normalize_category("Growth") == "Other"
    assert normalize_category("  ") is None

    assert parse_nav_value("1,234.5000") == 1234.5
    assert parse_nav_value("0") is None
    assert parse_nav_value("-5") is None
    assert parse_nav_value("nan") is None
    assert parse_nav_value("abc") is None
    assert parse_nav_value(None) is None

    assert parse_amfi_date("29-Dec-2026") == date(2026, 12, 29)
    assert parse_amfi_date("2026-12-29") == date(2026, 12, 29)
    assert parse_amfi_date("not a date") is None
    assert parse_amfi_date(None) is None

    assert clean_scheme_name("  Fund   Name  -  Direct  Plan ") == "Fund Name - Direct Plan"
    assert derive_fund_name("HDFC Top 100 Fund - Direct Plan - Growth", "Direct", "Growth") == "HDFC Top 100 Fund"


def test_dedupe_records_keeps_last_occurrence() -> None:
    records = [{"id": 1, "v": "a"}, {"id": 2, "v": "b"}, {"id": 1, "v": "c"}]
    kept, removed = dedupe_records(records, key=lambda r: r["id"])
    assert removed == 1
    assert kept == [{"id": 2, "v": "b"}, {"id": 1, "v": "c"}]


def test_watchlist_bucket_classification_and_selection() -> None:
    assert bucket_for("Equity Scheme - Large Cap Fund", "XYZ Large Cap Fund - Direct Plan - Growth") == "large_cap"
    assert bucket_for("Equity Scheme - Mid Cap Fund", "XYZ Mid Cap Fund") == "mid_cap"
    assert bucket_for("Equity Scheme - Small Cap Fund", "XYZ Small Cap Fund") == "small_cap"
    assert bucket_for("Equity Scheme - Flexi Cap Fund", "XYZ Flexi Cap Fund") == "flexi_cap"
    assert bucket_for("Equity Scheme - ELSS", "XYZ ELSS Tax Saver") == "elss"
    assert bucket_for("Hybrid Scheme - Aggressive Hybrid Fund", "XYZ Aggressive Hybrid") == "hybrid"
    assert bucket_for("Debt Scheme - Short Duration Fund", "XYZ Short Duration Fund") == "debt"
    assert bucket_for("Debt Scheme - Gilt Fund", "XYZ Gilt Fund") == "debt"
    assert bucket_for("Other Scheme - Index Funds", "XYZ Nifty 50 Index Fund") == "index"
    assert bucket_for("Other Scheme - Index Funds", "XYZ Nifty Bank Index Fund") is None  # sectoral index excluded
    assert bucket_for("Debt Scheme - Liquid Fund", "XYZ Liquid Fund") is None  # liquid funds are not a bucket
    assert bucket_for(None, "Unknown fund") is None

    from datetime import date as d

    base = {"amc_name": "HDFC Mutual Fund", "latest_nav": 10.0, "latest_nav_date": d(2026, 12, 29), "nav_date": d(2026, 12, 29)}
    candidates = [
        {**base, "scheme_code": 1, "scheme_name": "HDFC Large Cap Fund - Direct Plan - Growth", "category": "Equity Scheme - Large Cap Fund", "plan": "Direct", "option": "Growth", "is_growth": True},
        {**base, "scheme_code": 2, "scheme_name": "HDFC Large Cap Fund - Regular Plan - Growth", "category": "Equity Scheme - Large Cap Fund", "plan": "Regular", "option": "Growth", "is_growth": True},
        {**base, "scheme_code": 3, "scheme_name": "HDFC Large Cap Fund - Direct Plan - IDCW", "category": "Equity Scheme - Large Cap Fund", "plan": "Direct", "option": "IDCW", "is_growth": False},
        {**base, "scheme_code": 4, "scheme_name": "HDFC Short Duration Fund - Direct Plan - Growth", "category": "Debt Scheme - Short Duration Fund", "plan": "Direct", "option": "Growth", "is_growth": True},
        {**base, "scheme_code": 5, "scheme_name": "Other AMC Short Duration Fund - Direct Plan - Growth", "amc_name": "Some Other AMC", "category": "Debt Scheme - Short Duration Fund", "plan": "Direct", "option": "Growth", "is_growth": True},
    ]
    selected = select_watchlist(candidates, amc_names=["HDFC Mutual Fund"], max_per_bucket=1)
    codes = [r["scheme_code"] for r in selected]
    assert codes == [1, 4]  # only Direct+Growth of the chosen AMC, one per bucket
    assert {r["watchlist_bucket"] for r in selected} == {"large_cap", "debt"}


def test_validate_record_rules() -> None:
    today = date(2026, 12, 30)
    good = {"scheme_code": 100001, "nav": 12.5, "nav_date": date(2026, 12, 29)}
    assert validate_record(good, today=today) == []
    assert validate_record({**good, "scheme_code": 0}, today=today)
    assert validate_record({**good, "scheme_code": True}, today=today)
    assert validate_record({**good, "nav": -1}, today=today)
    assert validate_record({**good, "nav": float("nan")}, today=today)
    assert validate_record({**good, "nav": 2_000_000}, today=today)
    assert validate_record({**good, "nav_date": today + timedelta(days=1)}, today=today)
    assert validate_record({**good, "nav_date": date(1990, 1, 1)}, today=today)
    assert validate_record({**good, "nav_date": "2026-12-29"}, today=today)


def test_validate_series_reports_structure_and_outliers() -> None:
    start = date(2026, 1, 1)
    points = [
        (start, 100.0),
        (start + timedelta(days=1), 105.0),
        (start + timedelta(days=1), 106.0),  # duplicate date
        (start + timedelta(days=2), 0.0),  # non-positive
        (start + timedelta(days=3), float("inf")),  # non-finite
        (start + timedelta(days=4), 300.0),  # +~185% move from 105 (after dropping invalid points)
    ]
    report = validate_series(points)  # type: ignore[arg-type]
    assert report["valid"] is False
    assert report["errors"] == ["1 non-positive NAV values", "1 non-finite NAV values"]
    assert report["observations"] == 3
    assert report["duplicate_dates"] == 1
    assert report["first_date"] == "2026-01-01" and report["last_date"] == "2026-01-05"
    assert report["max_gap_days"] == 3
    assert len(report["large_moves"]) == 1 and report["large_moves"][0]["date"] == "2026-01-05"

    clean_report = validate_series([(start, 100.0), (start + timedelta(days=1), 101.0)])
    assert clean_report["valid"] is True and clean_report["errors"] == [] and clean_report["warnings"] == []
    assert validate_series([])["observations"] == 0
