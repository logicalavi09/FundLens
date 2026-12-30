"""Unit tests for the FundLens financial analytics engine (hand-verifiable values)."""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from app.services.analytics import (
    calculate_annualized_volatility,
    calculate_cagr,
    calculate_max_drawdown,
    calculate_period_returns,
    calculate_rolling_returns,
    calculate_sharpe_ratio,
    compute_fund_metrics,
    prepare_series,
)


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def daily_pairs(values, start="2020-01-01"):
    start_d = pd.Timestamp(start)
    return [(start_d + pd.Timedelta(days=i), float(v)) for i, v in enumerate(values)]


def bday_series(values, start="2020-01-01"):
    idx = pd.bdate_range(start=start, periods=len(values))
    return pd.Series(np.asarray(values, dtype="float64"), index=idx, name="nav")


def growing_bday_series(years: float, annual_rate: float = 0.10, start="2020-01-01", start_nav: float = 100.0):
    n_bdays = int(years * 252) + 5
    idx = pd.bdate_range(start=start, periods=n_bdays)
    days = (idx - idx[0]).days.to_numpy(dtype="float64")
    nav = start_nav * (1.0 + annual_rate) ** (days / 365.0)
    return pd.Series(nav, index=idx, name="nav")


# --------------------------------------------------------------------------- #
# prepare_series
# --------------------------------------------------------------------------- #
class TestPrepareSeries:
    def test_sorts_dedupes_and_drops_invalid_values(self):
        raw = [
            ("2024-01-03", 103.0),
            ("2024-01-01", 100.0),
            ("2024-01-02", 0.0),  # invalid (non-positive)
            ("2024-01-02", 102.0),
            ("2024-01-02", 102.5),  # duplicate date: last wins
            ("2024-01-04", -5.0),  # invalid
            ("2024-01-05", float("nan")),
            ("2024-01-08", float("inf")),
            ("not-a-date", 99.0),
            ("2024-01-09", 109.0),
        ]
        s = prepare_series(raw)
        assert list(s.index.strftime("%Y-%m-%d")) == ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-09"]
        assert list(s.to_numpy()) == [100.0, 102.5, 103.0, 109.0]

    def test_normalizes_timezone_aware_series(self):
        idx = pd.to_datetime(["2024-01-01T15:00:00+05:30", "2024-01-02T09:00:00+05:30"])
        s = prepare_series(pd.Series([10.0, 11.0], index=idx))
        assert s.index.tz is None
        assert list(s.index.strftime("%Y-%m-%d")) == ["2024-01-01", "2024-01-02"]

    def test_accepts_dataframe(self):
        df = pd.DataFrame({"nav_date": ["2024-01-02", "2024-01-01"], "nav": [20.0, 10.0]})
        s = prepare_series(df)
        assert list(s.to_numpy()) == [10.0, 20.0]

    def test_empty_input(self):
        assert len(prepare_series([])) == 0


# --------------------------------------------------------------------------- #
# CAGR
# --------------------------------------------------------------------------- #
class TestCAGR:
    def test_exact_one_year(self):
        result = calculate_cagr([(date(2021, 1, 1), 100.0), (date(2022, 1, 1), 110.0)])
        assert result["status"] == "ok"
        assert result["value"] == pytest.approx(0.10, abs=1e-12)
        assert result["calendar_days"] == 365
        assert result["absolute_return"] == pytest.approx(0.10)

    def test_multi_year_uses_365_day_year(self):
        start, end = date(2020, 1, 1), date(2023, 1, 1)
        days = (end - start).days
        result = calculate_cagr([(start, 100.0), (end, 200.0)])
        expected = (200.0 / 100.0) ** (365.0 / days) - 1.0
        assert result["calendar_days"] == days == 1096  # includes 2020 leap day
        assert result["value"] == pytest.approx(expected, rel=1e-12)
        assert result["value"] == pytest.approx(0.2595, abs=1e-3)

    def test_loss_is_negative(self):
        result = calculate_cagr([(date(2021, 1, 1), 100.0), (date(2022, 1, 1), 80.0)])
        assert result["value"] == pytest.approx(-0.20, abs=1e-12)

    def test_window_with_insufficient_history_is_explicit(self):
        two_years = [(date(2023, 1, 1), 100.0), (date(2025, 1, 1), 150.0)]
        result = calculate_cagr(two_years, start_date=date(2020, 1, 1), end_date=date(2025, 1, 1))
        assert result["status"] == "insufficient_data"
        assert "value" not in result
        assert "reason" in result

    def test_requires_two_observations(self):
        assert calculate_cagr([(date(2024, 1, 1), 100.0)])["status"] == "insufficient_data"

    def test_start_equal_to_end_is_insufficient(self):
        series = [(date(2024, 1, 1), 100.0), (date(2024, 1, 2), 101.0)]
        assert calculate_cagr(series, start_date=date(2024, 1, 2), end_date=date(2024, 1, 2))["status"] == "insufficient_data"

    def test_invalid_nav_values_are_ignored(self):
        series = [(date(2021, 1, 1), -100.0), (date(2021, 1, 1), 100.0), (date(2022, 1, 1), 0.0), (date(2022, 1, 1), 110.0)]
        result = calculate_cagr(series)
        assert result["status"] == "ok"
        assert result["value"] == pytest.approx(0.10, abs=1e-12)

    def test_explicit_dates_use_last_observation_on_or_before(self):
        series = daily_pairs([100.0] * 30 + [110.0] * 31)  # 2020-01-01 .. 2020-03-01
        result = calculate_cagr(series, start_date=date(2020, 1, 1), end_date=date(2020, 2, 29))
        assert result["end_date"] == "2020-02-29"
        assert result["start_date"] == "2020-01-01"
        assert result["calendar_days"] == 59


# --------------------------------------------------------------------------- #
# Volatility
# --------------------------------------------------------------------------- #
class TestVolatility:
    def test_matches_manual_formula(self):
        rng = np.random.default_rng(42)
        returns = rng.normal(0.0005, 0.01, size=120)
        nav = 100.0 * np.cumprod(1.0 + returns)
        nav = np.concatenate([[100.0], nav])
        s = bday_series(nav)
        result = calculate_annualized_volatility(s)
        expected_daily = pd.Series(nav).pct_change().dropna().std(ddof=1)
        assert result["status"] == "ok"
        assert result["observations"] == 120
        assert result["value"] == pytest.approx(expected_daily * math.sqrt(252), rel=1e-9)
        assert result["annualization_factor"] == 252

    def test_zero_dispersion_is_insufficient(self):
        s = bday_series([100.0] * 80)
        result = calculate_annualized_volatility(s)
        assert result["status"] == "insufficient_data"

    def test_too_few_observations(self):
        s = bday_series([100, 101, 102, 103, 104, 105])
        result = calculate_annualized_volatility(s)
        assert result["status"] == "insufficient_data"
        assert result["observations"] == 5

    def test_window_years_limits_sample(self):
        rng = np.random.default_rng(7)
        nav = np.concatenate([[100.0], 100.0 * np.cumprod(1.0 + rng.normal(0, 0.01, 1300))])
        s = bday_series(nav, start="2020-01-01")
        full = calculate_annualized_volatility(s)
        one_year = calculate_annualized_volatility(s, window_years=1)
        assert full["observations"] > one_year["observations"]
        assert one_year["observations"] in range(240, 265)
        assert one_year["start_date"] > full["start_date"]


# --------------------------------------------------------------------------- #
# Maximum drawdown
# --------------------------------------------------------------------------- #
class TestMaxDrawdown:
    def test_known_path(self):
        values = [(date(2024, 1, 1) + timedelta(days=i), v) for i, v in enumerate([100.0, 120.0, 90.0, 130.0, 117.0])]
        result = calculate_max_drawdown(values)
        assert result["status"] == "ok"
        assert result["value"] == pytest.approx(-0.25, abs=1e-12)  # 90 / 120 - 1
        assert result["decline_pct"] == pytest.approx(0.25)
        assert result["peak_date"] == "2024-01-02"
        assert result["trough_date"] == "2024-01-03"
        assert result["recovery_date"] == "2024-01-04"
        assert result["recovery_days"] == 2
        assert result["current_drawdown"] == pytest.approx(117.0 / 130.0 - 1.0)

    def test_monotonic_increase_has_zero_drawdown(self):
        s = bday_series([100, 105, 110, 120])
        result = calculate_max_drawdown(s)
        assert result["status"] == "ok"
        assert result["value"] == 0.0

    def test_unrecovered_drawdown(self):
        s = bday_series([100, 150, 100, 110])
        result = calculate_max_drawdown(s)
        assert result["value"] == pytest.approx(100.0 / 150.0 - 1.0)
        assert result["recovery_date"] is None
        assert result["recovery_days"] is None
        assert result["current_drawdown"] == pytest.approx(110.0 / 150.0 - 1.0)

    def test_multiple_drawdowns_picks_deepest(self):
        s = bday_series([100, 110, 99, 120, 60, 130])
        result = calculate_max_drawdown(s)
        assert result["value"] == pytest.approx(-0.5)
        assert result["trough_date"] == s.index[4].strftime("%Y-%m-%d")

    def test_requires_two_points(self):
        assert calculate_max_drawdown([(date(2024, 1, 1), 100.0)])["status"] == "insufficient_data"


# --------------------------------------------------------------------------- #
# Sharpe ratio
# --------------------------------------------------------------------------- #
class TestSharpe:
    def test_matches_manual_formula(self):
        rng = np.random.default_rng(123)
        returns = rng.normal(0.0006, 0.008, size=300)
        nav = np.concatenate([[100.0], 100.0 * np.cumprod(1.0 + returns)])
        s = bday_series(nav)
        rf = 0.065
        result = calculate_sharpe_ratio(s, risk_free_rate_annual=rf)
        daily_rf = (1 + rf) ** (1 / 252) - 1
        expected = (returns - daily_rf).mean() * 252 / (returns.std(ddof=1) * math.sqrt(252))
        assert result["status"] == "ok"
        assert result["value"] == pytest.approx(expected, rel=1e-9)
        assert result["risk_free_rate_annual"] == rf
        assert result["daily_risk_free_rate"] == pytest.approx(daily_rf, rel=1e-12)
        assert result["annualized_excess_return"] == pytest.approx((returns - daily_rf).mean() * 252)
        assert result["annualized_volatility"] == pytest.approx(returns.std(ddof=1) * math.sqrt(252))

    def test_higher_risk_free_rate_lowers_sharpe(self):
        s = growing_bday_series(2.0)
        low = calculate_sharpe_ratio(s, risk_free_rate_annual=0.04)
        high = calculate_sharpe_ratio(s, risk_free_rate_annual=0.10)
        assert low["value"] > high["value"]

    def test_insufficient_observations(self):
        s = bday_series([100 + i for i in range(20)])
        result = calculate_sharpe_ratio(s)
        assert result["status"] == "insufficient_data"
        assert result["observations"] == 19

    def test_flat_series_insufficient(self):
        s = growing_bday_series(1.0, annual_rate=0.0)
        assert calculate_sharpe_ratio(s)["status"] == "insufficient_data"


# --------------------------------------------------------------------------- #
# Rolling returns
# --------------------------------------------------------------------------- #
class TestRollingReturns:
    def test_constant_growth_fund(self):
        s = growing_bday_series(4.0, annual_rate=0.10)
        result = calculate_rolling_returns(s, 1)
        assert result["status"] == "ok"
        assert result["observations"] > 200
        assert result["mean"] == pytest.approx(0.10, abs=0.003)
        assert result["min"] == pytest.approx(0.10, abs=0.003)
        assert result["max"] == pytest.approx(0.10, abs=0.003)
        assert result["pct_positive"] == 1.0
        assert result["median"] == pytest.approx(0.10, abs=0.003)

    def test_no_partial_or_lookahead_windows(self):
        s = growing_bday_series(4.0)
        result = calculate_rolling_returns(s, 1)
        last_date = s.index[-1]
        for point in result["series"]:
            start = pd.Timestamp(point["start_date"])
            end = pd.Timestamp(point["end_date"])
            assert end >= start + pd.DateOffset(years=1)
            assert end <= last_date
            expected = (float(s.loc[end]) / float(s.loc[start])) ** (365.0 / (end - start).days) - 1.0
            assert point["annualized_return"] == pytest.approx(expected, rel=1e-9)

    def test_future_data_does_not_change_completed_windows(self):
        s = growing_bday_series(4.0, annual_rate=0.12)
        cutoff = s.index[int(len(s) * 0.8)]
        full = calculate_rolling_returns(s, 1, series_points=1000)
        truncated = calculate_rolling_returns(s.loc[:cutoff], 1, series_points=1000)
        full_map = {(p["start_date"], p["end_date"]): p["annualized_return"] for p in full["series"]}
        common = [(p["start_date"], p["end_date"]) for p in truncated["series"]]
        assert len(common) > 0
        for key in common:
            assert full_map[key] == pytest.approx(next(p["annualized_return"] for p in truncated["series"] if (p["start_date"], p["end_date"]) == key), rel=1e-12)

    def test_insufficient_history(self):
        s = growing_bday_series(0.8)
        result = calculate_rolling_returns(s, 1)
        assert result["status"] == "insufficient_data"

    def test_three_year_window_with_two_years_history(self):
        s = growing_bday_series(2.0)
        assert calculate_rolling_returns(s, 3)["status"] == "insufficient_data"

    def test_monthly_step_has_fewer_windows(self):
        s = growing_bday_series(3.0)
        daily = calculate_rolling_returns(s, 1, step="daily")
        monthly = calculate_rolling_returns(s, 1, step="monthly")
        assert monthly["status"] == "ok"
        assert monthly["observations"] < daily["observations"]

    def test_negative_returns_detected(self):
        s = growing_bday_series(3.0, annual_rate=-0.05)
        result = calculate_rolling_returns(s, 1)
        assert result["status"] == "ok"
        assert result["pct_positive"] == 0.0
        assert result["max"] < 0


# --------------------------------------------------------------------------- #
# Period returns + orchestration
# --------------------------------------------------------------------------- #
class TestPeriodReturnsAndOrchestration:
    def test_period_return_availability_by_history_length(self):
        s = growing_bday_series(2.0, annual_rate=0.12)
        result = calculate_period_returns(s)
        for label in ("1M", "3M", "6M", "1Y"):
            assert result[label]["status"] == "ok", label
        assert result["1M"]["annualized"] is False
        assert result["1Y"]["annualized"] is True
        assert result["1Y"]["value"] == pytest.approx(0.12, abs=0.005)
        assert result["1M"]["value"] == pytest.approx((1.12) ** (30 / 365) - 1, abs=0.002)
        assert result["3Y"]["status"] == "insufficient_data"
        assert result["5Y"]["status"] == "insufficient_data"

    def test_two_year_history_does_not_produce_three_or_five_year_metrics(self):
        s = growing_bday_series(2.0, annual_rate=0.15)
        payload = compute_fund_metrics(s)
        assert payload["status"] == "ok"
        assert payload["windows"]["1Y"]["status"] == "ok"
        assert payload["windows"]["1Y"]["cagr"]["value"] == pytest.approx(0.15, abs=0.005)
        assert payload["windows"]["3Y"]["status"] == "insufficient_data"
        assert payload["windows"]["5Y"]["status"] == "insufficient_data"
        assert payload["windows"]["3Y"]["cagr"]["status"] == "insufficient_data"
        assert payload["windows"]["5Y"]["cagr"]["status"] == "insufficient_data"
        assert payload["rolling_returns"]["1Y"]["status"] == "ok"
        assert payload["rolling_returns"]["3Y"]["status"] == "insufficient_data"
        assert payload["period_returns"]["5Y"]["status"] == "insufficient_data"

    def test_six_year_history_all_windows_available(self):
        s = growing_bday_series(6.0, annual_rate=0.11)
        payload = compute_fund_metrics(s)
        for name in ("1Y", "3Y", "5Y", "since_inception"):
            assert payload["windows"][name]["status"] == "ok", name
        for label in ("1M", "3M", "6M", "1Y", "3Y", "5Y"):
            assert payload["period_returns"][label]["status"] == "ok", label
        assert payload["rolling_returns"]["1Y"]["status"] == "ok"
        assert payload["rolling_returns"]["3Y"]["status"] == "ok"
        assert payload["rolling_returns"]["3Y"]["observations"] > 500
        for name in ("1Y", "3Y", "5Y"):
            window = payload["windows"][name]
            assert window["cagr"]["value"] == pytest.approx(0.11, abs=0.004)
            assert window["volatility"]["value"] >= 0
            assert window["max_drawdown"]["value"] <= 0
            assert window["sharpe"]["status"] == "ok"
        assert payload["windows"]["since_inception"]["cagr"]["value"] == pytest.approx(0.11, abs=0.002)
        assert payload["as_of_date"] == s.index[-1].strftime("%Y-%m-%d")
        assert payload["data_points"] == len(s)

    def test_empty_history(self):
        payload = compute_fund_metrics([])
        assert payload["status"] == "insufficient_data"
        assert payload["data_points"] == 0
        assert all(w["status"] == "insufficient_data" for w in payload["windows"].values())

    def test_single_point_history(self):
        payload = compute_fund_metrics([(date(2024, 1, 1), 100.0)])
        assert payload["status"] == "insufficient_data"
        assert payload["windows"]["1Y"]["status"] == "insufficient_data"

    def test_methodology_is_documented_in_payload(self):
        s = growing_bday_series(1.5)
        payload = compute_fund_metrics(s)
        m = payload["methodology"]
        assert m["trading_days_per_year"] == 252
        assert m["cagr_day_count"] == 365
        assert "risk_free_rate_annual" in m
        assert "insufficient_data" in m["window_availability"]

    def test_weekend_gap_within_tolerance_is_accepted(self):
        # End observation 2026-12-31, 1Y target 2025-12-31. Data exists only up to
        # 2025-12-29 before jumping to 2026-01-02 -> gap of 2 days, within tolerance.
        dates = [date(2025, 12, 29), date(2026, 1, 2), date(2026, 6, 30), date(2026, 12, 31)]
        result = calculate_annualized_volatility(
            [(d, 100.0 + i) for i, d in enumerate(dates)], window_years=1, min_observations=1
        )
        assert result["status"] == "ok"
        assert result["start_date"] == "2025-12-29"
        assert result["end_date"] == "2026-12-31"

    def test_gap_beyond_tolerance_is_insufficient(self):
        # No observation between 2025-12-20 and 2026-01-05 -> 11-day gap before target.
        dates = [date(2025, 12, 20)] + [date(2026, 1, 5) + timedelta(days=i) for i in range(0, 365, 5)] + [date(2026, 12, 31)]
        result = calculate_annualized_volatility(
            [(d, 100.0 + i) for i, d in enumerate(dates)], window_years=1, min_observations=1
        )
        assert result["status"] == "insufficient_data"
        assert "within 7 days" in result["reason"]

    def test_duplicate_and_unsorted_input_produces_identical_metrics(self):
        s = growing_bday_series(3.2)
        ordered = compute_fund_metrics(s)
        # Same observations in reverse order, plus a repeated row for one date.
        shuffled = list(reversed([(d, v) for d, v in s.items()])) + [(s.index[10], float(s.iloc[10]))]
        payload = compute_fund_metrics(shuffled)
        assert payload["windows"]["3Y"]["cagr"]["value"] == pytest.approx(ordered["windows"]["3Y"]["cagr"]["value"], rel=1e-12)
        assert payload["data_points"] == ordered["data_points"]
