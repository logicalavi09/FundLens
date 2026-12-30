"""FundLens financial analytics engine.

All metrics are computed deterministically from verified historical NAV series.
The LLM never performs these calculations – it only explains the output.

Conventions (also emitted in the `methodology` block of every metrics payload):

* NAV observations are trading-day observations of the scheme's Growth option.
  Growth-plan NAV already assumes distributions are reinvested, so it is the
  closest available total-return series in the AMFI feed. IDCW plans are never
  used for metric computation.
* Calendar-day CAGR uses a 365-day year:
      CAGR = (NAV_end / NAV_start) ** (365 / calendar_days) - 1
* Volatility and Sharpe annualise daily returns using 252 trading days:
      sigma_annual = stdev(daily_returns, ddof=1) * sqrt(252)
      Sharpe = mean(daily_return - daily_rf) * 252 / sigma_annual
  where daily_rf = (1 + risk_free_rate_annual) ** (1/252) - 1.
* Maximum drawdown is the largest peak-to-trough decline of the NAV path:
      drawdown_t = NAV_t / running_max(NAV)_t - 1
* Non-trading days are not interpolated or forward-filled; returns are measured
  between consecutive available NAV observations (no look-ahead bias).
* A window is only computed when the fund has NAV history covering the whole
  window. Overshoot of the target start date is allowed up to 7 calendar days
  (weekends / exchange holidays). Otherwise an explicit `insufficient_data`
  status is returned instead of silently computing a shorter window.
* All return / volatility / drawdown / Sharpe values are decimal fractions
  (0.1234 = 12.34%).
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from datetime import date, datetime
from typing import Any

import numpy as np
import pandas as pd

METHODOLOGY_VERSION = "v1"
TRADING_DAYS_PER_YEAR = 252
MIN_OBSERVATIONS_VOLATILITY = 30
MIN_OBSERVATIONS_SHARPE = 60
START_TOLERANCE_DAYS = 7
ROLLING_MIN_OBSERVATIONS = 20
PERIOD_RETURN_SPECS: dict[str, dict[str, Any]] = {
    "1M": {"days": 30, "annualized": False},
    "3M": {"days": 91, "annualized": False},
    "6M": {"days": 182, "annualized": False},
    "1Y": {"years": 1, "annualized": True},
    "3Y": {"years": 3, "annualized": True},
    "5Y": {"years": 5, "annualized": True},
}
WINDOW_SPECS: dict[str, int | None] = {"1Y": 1, "3Y": 3, "5Y": 5, "since_inception": None}
ROLLING_SPECS: dict[str, int] = {"1Y": 1, "3Y": 3}


# --------------------------------------------------------------------------- #
# Series preparation
# --------------------------------------------------------------------------- #
def _insufficient(reason: str, **extra: Any) -> dict[str, Any]:
    return {"status": "insufficient_data", "reason": reason, **extra}


def prepare_series(nav_points: Iterable[tuple[date | datetime | str, float]] | pd.Series | pd.DataFrame) -> pd.Series:
    """Normalise raw NAV data into a clean, sorted, de-duplicated float series.

    * accepts (date, nav) pairs, or a Series/DataFrame indexed by date
    * timestamps are normalised to midnight and made timezone-naive
    * duplicate dates keep the last observation
    * non-positive, missing and non-finite NAV values are removed
    * result is sorted ascending by date
    """
    if isinstance(nav_points, pd.DataFrame):
        frame = nav_points.copy()
        if frame.shape[1] >= 2:
            frame = frame.iloc[:, :2]
            frame.columns = ["date", "nav"]
        else:
            frame = frame.reset_index()
            frame = frame.iloc[:, :2]
            frame.columns = ["date", "nav"]
        idx = pd.to_datetime(frame["date"], errors="coerce")
        values = pd.to_numeric(frame["nav"], errors="coerce")
        series = pd.Series(values.to_numpy(), index=idx)
    elif isinstance(nav_points, pd.Series):
        series = nav_points.copy()
        series.index = pd.to_datetime(series.index, errors="coerce")
        series = pd.to_numeric(series, errors="coerce")
    else:
        rows = list(nav_points)
        if not rows:
            return pd.Series(dtype="float64", name="nav", index=pd.DatetimeIndex([], name="date"))
        dates = [r[0] for r in rows]
        values = [r[1] for r in rows]
        series = pd.Series(pd.to_numeric(pd.Series(values), errors="coerce").to_numpy(), index=pd.to_datetime(pd.Series(dates), errors="coerce"))

    # Drop invalid timestamps, sort, de-duplicate keeping the latest row.
    series = series[~series.index.isna()]
    if getattr(series.index, "tz", None) is not None:
        series.index = series.index.tz_localize(None)
    series.index = series.index.normalize()
    series = series[~series.index.duplicated(keep="last")].sort_index()
    series = pd.to_numeric(series, errors="coerce")
    numeric = series.to_numpy(dtype="float64", na_value=np.nan)
    series = series[np.isfinite(numeric) & (numeric > 0)]
    series = series.astype("float64")
    series.name = "nav"
    series.index.name = "date"
    return series


def _ts_to_date(ts: pd.Timestamp) -> str:
    return ts.strftime("%Y-%m-%d")


def _window_bounds(series: pd.Series, *, years: int | None = None, days: int | None = None) -> tuple[pd.Timestamp, pd.Timestamp] | tuple[None, str]:
    """Return inclusive (start, end) timestamps for a trailing window, or (None, reason)."""
    end_ts = series.index[-1]
    if years is not None:
        target = end_ts - pd.DateOffset(years=years)
    else:
        target = end_ts - pd.Timedelta(days=int(days or 0))
    pos = int(series.index.searchsorted(target, side="right")) - 1
    if pos < 0:
        return None, f"history starts on {_ts_to_date(series.index[0])}, before the {years or days}-period start {_ts_to_date(target)} is unavailable"
    start_ts = series.index[pos]
    if (target - start_ts).days > START_TOLERANCE_DAYS:
        return None, f"no NAV observation within {START_TOLERANCE_DAYS} days of the target start date {_ts_to_date(target)}"
    return start_ts, end_ts


# --------------------------------------------------------------------------- #
# Core metric functions
# --------------------------------------------------------------------------- #
def calculate_cagr(
    nav: pd.Series,
    *,
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
) -> dict[str, Any]:
    """Compound annual growth rate over an explicit date range (365-day year)."""
    series = prepare_series(nav)
    if len(series) < 2:
        return _insufficient("at least two NAV observations are required")

    end_pos = len(series) - 1
    if end_date is not None:
        end_key = pd.Timestamp(end_date).normalize()
        end_pos = int(series.index.searchsorted(end_key, side="right")) - 1
        if end_pos < 0:
            return _insufficient("no NAV observation on or before the requested end date")

    if start_date is None:
        start_pos = 0
    else:
        start_key = pd.Timestamp(start_date).normalize()
        pos = int(series.index.searchsorted(start_key, side="right")) - 1
        if pos < 0:
            return _insufficient("no NAV observation on or before the requested start date")
        if (start_key - series.index[pos]).days > START_TOLERANCE_DAYS:
            return _insufficient(f"no NAV observation within {START_TOLERANCE_DAYS} days of the requested start date")
        start_pos = pos

    if start_pos >= end_pos:
        return _insufficient("start date must be earlier than end date with at least two NAV observations")

    start_ts, end_ts = series.index[start_pos], series.index[end_pos]
    calendar_days = (end_ts - start_ts).days
    if calendar_days <= 0:
        return _insufficient("window must span at least one calendar day")

    start_nav, end_nav = float(series.iloc[start_pos]), float(series.iloc[end_pos])
    value = (end_nav / start_nav) ** (365.0 / calendar_days) - 1.0
    return {
        "status": "ok",
        "value": float(value),
        "start_date": _ts_to_date(start_ts),
        "end_date": _ts_to_date(end_ts),
        "start_nav": start_nav,
        "end_nav": end_nav,
        "calendar_days": int(calendar_days),
        "absolute_return": float(end_nav / start_nav - 1.0),
    }


def calculate_period_returns(nav: pd.Series) -> dict[str, dict[str, Any]]:
    """Trailing point-to-point returns for 1M/3M/6M (absolute) and 1Y/3Y/5Y (CAGR)."""
    series = prepare_series(nav)
    result: dict[str, dict[str, Any]] = {}
    if len(series) < 2:
        for label in PERIOD_RETURN_SPECS:
            result[label] = _insufficient("at least two NAV observations are required")
        return result

    for label, spec in PERIOD_RETURN_SPECS.items():
        years = spec.get("years")
        if years is not None:
            bounds = _window_bounds(series, years=years)
            if isinstance(bounds[0], str) or bounds[0] is None:
                result[label] = _insufficient(str(bounds[1]), annualized=True)
                continue
            start_ts, end_ts = bounds  # type: ignore[misc]
            start_pos = int(series.index.get_loc(start_ts))
            end_pos = len(series) - 1
            days = (end_ts - start_ts).days
            start_nav, end_nav = float(series.iloc[start_pos]), float(series.iloc[end_pos])
            absolute = end_nav / start_nav - 1.0
            result[label] = {
                "status": "ok",
                "annualized": True,
                "value": float((1.0 + absolute) ** (365.0 / days) - 1.0),
                "absolute_return": float(absolute),
                "start_date": _ts_to_date(start_ts),
                "end_date": _ts_to_date(end_ts),
                "calendar_days": int(days),
            }
        else:
            bounds = _window_bounds(series, days=spec["days"])
            if bounds[0] is None or isinstance(bounds[0], str):
                result[label] = _insufficient(str(bounds[1]), annualized=False)
                continue
            start_ts, end_ts = bounds  # type: ignore[misc]
            start_pos = int(series.index.get_loc(start_ts))
            start_nav, end_nav = float(series.iloc[start_pos]), float(series.iloc[-1])
            result[label] = {
                "status": "ok",
                "annualized": False,
                "value": float(end_nav / start_nav - 1.0),
                "absolute_return": float(end_nav / start_nav - 1.0),
                "start_date": _ts_to_date(start_ts),
                "end_date": _ts_to_date(end_ts),
                "calendar_days": int((end_ts - start_ts).days),
            }
    return result


def _daily_returns(window: pd.Series) -> pd.Series:
    values = window.to_numpy(dtype="float64")
    if len(values) < 2:
        return pd.Series(dtype="float64")
    returns = values[1:] / values[:-1] - 1.0
    return pd.Series(returns, index=window.index[1:])


def calculate_annualized_volatility(
    nav: pd.Series,
    *,
    window_years: int | None = None,
    trading_days: int = TRADING_DAYS_PER_YEAR,
    min_observations: int = MIN_OBSERVATIONS_VOLATILITY,
) -> dict[str, Any]:
    """Annualised standard deviation of daily returns (sample std, ddof=1)."""
    series = prepare_series(nav)
    if window_years is None:
        window = series
    else:
        bounds = _window_bounds(series, years=window_years)
        if bounds[0] is None or isinstance(bounds[0], str):
            return _insufficient(str(bounds[1]))
        window = series.loc[bounds[0]: bounds[1]]  # type: ignore[index]

    returns = _daily_returns(window).dropna()
    if len(returns) < min_observations:
        return _insufficient(
            f"at least {min_observations} daily returns are required, found {len(returns)}",
            observations=int(len(returns)),
        )
    daily_std = float(returns.std(ddof=1))
    if not math.isfinite(daily_std) or daily_std <= 0:
        return _insufficient("daily returns have zero or undefined dispersion")
    annualized = daily_std * math.sqrt(trading_days)
    return {
        "status": "ok",
        "value": float(annualized),
        "daily_volatility": daily_std,
        "observations": int(len(returns)),
        "annualization_factor": int(trading_days),
        "start_date": _ts_to_date(window.index[0]),
        "end_date": _ts_to_date(window.index[-1]),
        "start_nav": float(window.iloc[0]),
        "end_nav": float(window.iloc[-1]),
    }


def calculate_max_drawdown(
    nav: pd.Series,
    *,
    window_years: int | None = None,
) -> dict[str, Any]:
    """Maximum peak-to-trough decline of the NAV path within the window."""
    series = prepare_series(nav)
    if window_years is None:
        window = series
    else:
        bounds = _window_bounds(series, years=window_years)
        if bounds[0] is None or isinstance(bounds[0], str):
            return _insufficient(str(bounds[1]))
        window = series.loc[bounds[0]: bounds[1]]  # type: ignore[index]

    if len(window) < 2:
        return _insufficient("at least two NAV observations are required")

    values = window.to_numpy(dtype="float64")
    dates = window.index
    running_max = np.maximum.accumulate(values)
    drawdowns = values / running_max - 1.0
    trough_pos = int(np.argmin(drawdowns))
    max_drawdown = float(drawdowns[trough_pos])
    if max_drawdown >= 0 or trough_pos == 0:
        return {
            "status": "ok",
            "value": 0.0,
            "decline_pct": 0.0,
            "peak_date": _ts_to_date(dates[0]),
            "trough_date": _ts_to_date(dates[trough_pos]),
            "recovery_date": _ts_to_date(dates[trough_pos]),
            "peak_nav": float(values[trough_pos]),
            "trough_nav": float(values[trough_pos]),
            "recovery_days": 0,
            "current_drawdown": float(drawdowns[-1]),
            "observations": int(len(window)),
        }

    peak_pos = int(np.argmax(values[: trough_pos + 1]))
    peak_value = float(values[peak_pos])
    recovery_pos: int | None = None
    for pos in range(trough_pos + 1, len(values)):
        if values[pos] >= peak_value:
            recovery_pos = pos
            break
    recovery_days = int((dates[recovery_pos] - dates[peak_pos]).days) if recovery_pos is not None else None

    return {
        "status": "ok",
        "value": max_drawdown,
        "decline_pct": abs(max_drawdown),
        "peak_date": _ts_to_date(dates[peak_pos]),
        "trough_date": _ts_to_date(dates[trough_pos]),
        "recovery_date": _ts_to_date(dates[recovery_pos]) if recovery_pos is not None else None,
        "peak_nav": peak_value,
        "trough_nav": float(values[trough_pos]),
        "recovery_days": recovery_days,
        "current_drawdown": float(drawdowns[-1]),
        "observations": int(len(window)),
    }


def calculate_sharpe_ratio(
    nav: pd.Series,
    *,
    window_years: int | None = None,
    risk_free_rate_annual: float = 0.065,
    trading_days: int = TRADING_DAYS_PER_YEAR,
    min_observations: int = MIN_OBSERVATIONS_SHARPE,
) -> dict[str, Any]:
    """Annualised Sharpe ratio using compatible daily excess-return assumptions."""
    series = prepare_series(nav)
    if window_years is None:
        window = series
    else:
        bounds = _window_bounds(series, years=window_years)
        if bounds[0] is None or isinstance(bounds[0], str):
            return _insufficient(str(bounds[1]))
        window = series.loc[bounds[0]: bounds[1]]  # type: ignore[index]

    returns = _daily_returns(window).dropna()
    if len(returns) < min_observations:
        return _insufficient(
            f"at least {min_observations} daily returns are required, found {len(returns)}",
            observations=int(len(returns)),
        )
    daily_rf = (1.0 + risk_free_rate_annual) ** (1.0 / trading_days) - 1.0
    excess = returns.to_numpy(dtype="float64") - daily_rf
    mean_excess = float(np.mean(excess))
    daily_std = float(returns.std(ddof=1))
    if not math.isfinite(daily_std) or daily_std <= 0:
        return _insufficient("daily returns have zero or undefined dispersion")

    annualized_excess_return = mean_excess * trading_days
    annualized_volatility = daily_std * math.sqrt(trading_days)
    return {
        "status": "ok",
        "value": float(annualized_excess_return / annualized_volatility),
        "annualized_excess_return": float(annualized_excess_return),
        "annualized_volatility": float(annualized_volatility),
        "risk_free_rate_annual": float(risk_free_rate_annual),
        "daily_risk_free_rate": float(daily_rf),
        "observations": int(len(returns)),
        "start_date": _ts_to_date(window.index[0]),
        "end_date": _ts_to_date(window.index[-1]),
    }


def calculate_rolling_returns(
    nav: pd.Series,
    window_years: int,
    *,
    step: str = "daily",
    min_observations: int = ROLLING_MIN_OBSERVATIONS,
    series_points: int = 150,
) -> dict[str, Any]:
    """Overlapping rolling annualised returns for every start date in the window.

    For each trading day ``i`` the end date is the first NAV observation on or
    after ``date_i + window_years``. Windows without a complete future end
    point are excluded, so no look-ahead or partial-window bias is introduced.
    """
    if window_years <= 0:
        return _insufficient("window_years must be positive")
    if step not in {"daily", "monthly"}:
        return _insufficient("step must be 'daily' or 'monthly'")

    series = prepare_series(nav)
    n = len(series)
    if n < 2:
        return _insufficient("at least two NAV observations are required")

    dates = series.index
    values = series.to_numpy(dtype="float64")
    target_dates = dates + pd.DateOffset(years=window_years)
    end_positions = dates.searchsorted(target_dates, side="left")

    start_positions = np.arange(n)
    if step == "monthly":
        keys = dates.to_period("M")
        is_month_end = np.append(keys[1:] != keys[:-1], True)
        start_positions = start_positions[is_month_end]

    valid_starts = start_positions[end_positions[start_positions] < n]
    if len(valid_starts) == 0:
        return _insufficient(
            f"history of {n} observations is too short for a complete {window_years}-year rolling window"
        )
    ends = end_positions[valid_starts]
    spans_days = (dates[ends] - dates[valid_starts]).days.to_numpy(dtype="float64")
    growth = values[ends] / values[valid_starts]
    annualized = growth ** (365.0 / spans_days) - 1.0

    if len(annualized) < min_observations and step == "daily":
        return _insufficient(
            f"only {len(annualized)} rolling windows available; at least {min_observations} required",
            observations=int(len(annualized)),
        )
    if len(annualized) == 0:
        return _insufficient("no complete rolling windows available")

    sample_positions = np.linspace(0, len(annualized) - 1, num=min(series_points, len(annualized)), dtype=int)
    chart = [
        {
            "start_date": _ts_to_date(dates[valid_starts[p]]),
            "end_date": _ts_to_date(dates[ends[p]]),
            "annualized_return": float(annualized[p]),
        }
        for p in sample_positions
    ]

    return {
        "status": "ok",
        "window_years": int(window_years),
        "step": step,
        "observations": int(len(annualized)),
        "min": float(np.min(annualized)),
        "max": float(np.max(annualized)),
        "mean": float(np.mean(annualized)),
        "median": float(np.median(annualized)),
        "p10": float(np.percentile(annualized, 10)),
        "p25": float(np.percentile(annualized, 25)),
        "p75": float(np.percentile(annualized, 75)),
        "p90": float(np.percentile(annualized, 90)),
        "pct_positive": float(np.mean(annualized > 0)),
        "latest": float(annualized[-1]),
        "first_start_date": _ts_to_date(dates[valid_starts[0]]),
        "last_start_date": _ts_to_date(dates[valid_starts[-1]]),
        "last_end_date": _ts_to_date(dates[ends[-1]]),
        "series": chart,
    }


# --------------------------------------------------------------------------- #
# Orchestration
# --------------------------------------------------------------------------- #
def compute_fund_metrics(
    nav_points: Iterable[tuple[date | datetime | str, float]] | pd.Series | pd.DataFrame,
    *,
    risk_free_rate_annual: float = 0.065,
    trading_days: int = TRADING_DAYS_PER_YEAR,
    include_rolling: bool = True,
) -> dict[str, Any]:
    """Compute the full metrics payload for one fund from its NAV history."""
    series = prepare_series(nav_points)
    methodology = {
        "version": METHODOLOGY_VERSION,
        "cagr_day_count": 365,
        "trading_days_per_year": trading_days,
        "volatility": "sample standard deviation (ddof=1) of daily returns x sqrt(trading_days_per_year)",
        "sharpe": "mean daily excess return x trading_days_per_year / annualised volatility; daily risk-free rate = (1+annual_rf)^(1/trading_days)-1",
        "risk_free_rate_annual": risk_free_rate_annual,
        "max_drawdown": "minimum of NAV / running peak NAV - 1 over the window",
        "start_tolerance_days": START_TOLERANCE_DAYS,
        "min_observations_volatility": MIN_OBSERVATIONS_VOLATILITY,
        "min_observations_sharpe": MIN_OBSERVATIONS_SHARPE,
        "rolling_returns": f"overlapping windows, daily step, minimum {ROLLING_MIN_OBSERVATIONS} windows; end = first NAV on/after start + window",
        "nav_basis": "AMFI published NAV of Growth option schemes (distributions assumed reinvested); IDCW schemes excluded",
        "non_trading_days": "not interpolated; returns measured between consecutive available NAV observations",
        "units": "decimal fractions (0.1234 = 12.34%)",
        "look_ahead_bias": "none; every window only uses observations available on or before its end date",
        "window_availability": "a trailing window is computed only if NAV history covers the full window; otherwise status = insufficient_data",
    }
    if len(series) == 0:
        empty_windows = {name: {"status": "insufficient_data", "reason": "no NAV history available"} for name in WINDOW_SPECS}
        return {
            "schema_version": METHODOLOGY_VERSION,
            "status": "insufficient_data",
            "reason": "no NAV history available",
            "as_of_date": None,
            "history_start_date": None,
            "history_end_date": None,
            "data_points": 0,
            "period_returns": {label: _insufficient("no NAV history available") for label in PERIOD_RETURN_SPECS},
            "windows": empty_windows,
            "rolling_returns": {label: _insufficient("no NAV history available") for label in ROLLING_SPECS},
            "methodology": methodology,
        }

    payload: dict[str, Any] = {
        "schema_version": METHODOLOGY_VERSION,
        "status": "ok" if len(series) >= 2 else "insufficient_data",
        "as_of_date": _ts_to_date(series.index[-1]),
        "history_start_date": _ts_to_date(series.index[0]),
        "history_end_date": _ts_to_date(series.index[-1]),
        "data_points": int(len(series)),
        "period_returns": calculate_period_returns(series),
        "windows": {},
        "rolling_returns": {},
        "methodology": methodology,
    }
    if len(series) < 2:
        payload["reason"] = "at least two NAV observations are required"

    windows: dict[str, Any] = {}
    for name, years in WINDOW_SPECS.items():
        if years is None:
            if len(series) < 2:
                windows[name] = {"status": "insufficient_data", "reason": "at least two NAV observations are required"}
                continue
            cagr = calculate_cagr(series, start_date=series.index[0], end_date=series.index[-1])
            vol = calculate_annualized_volatility(series, trading_days=trading_days)
            sharpe = calculate_sharpe_ratio(series, risk_free_rate_annual=risk_free_rate_annual, trading_days=trading_days)
            dd = calculate_max_drawdown(series)
            start = _ts_to_date(series.index[0])
            end = _ts_to_date(series.index[-1])
            days = int((series.index[-1] - series.index[0]).days)
        else:
            bounds = _window_bounds(series, years=years)
            if bounds[0] is None or isinstance(bounds[0], str):
                reason = str(bounds[1])
                cagr = _insufficient(reason)
                vol = _insufficient(reason)
                sharpe = _insufficient(reason)
                dd = _insufficient(reason)
                start = end = None
                days = None
            else:
                start_ts, end_ts = bounds  # type: ignore[misc]
                start, end = _ts_to_date(start_ts), _ts_to_date(end_ts)
                days = int((end_ts - start_ts).days)
                cagr = calculate_cagr(series, start_date=start_ts, end_date=end_ts)
                vol = calculate_annualized_volatility(series, window_years=years, trading_days=trading_days)
                sharpe = calculate_sharpe_ratio(
                    series, window_years=years, risk_free_rate_annual=risk_free_rate_annual, trading_days=trading_days
                )
                dd = calculate_max_drawdown(series, window_years=years)

        statuses = [cagr.get("status"), vol.get("status"), sharpe.get("status"), dd.get("status")]
        window_status = (
            "ok" if all(s == "ok" for s in statuses) else ("partial" if cagr.get("status") == "ok" else "insufficient_data")
        )
        windows[name] = {
            "status": window_status,
            "years": years,
            "start_date": start,
            "end_date": end,
            "calendar_days": days,
            "cagr": cagr,
            "volatility": vol,
            "sharpe": sharpe,
            "max_drawdown": dd,
        }
        if window_status != "ok":
            windows[name]["reason"] = cagr.get("reason") or vol.get("reason") or "insufficient history"
    payload["windows"] = windows

    rolling: dict[str, Any] = {}
    for label, years in ROLLING_SPECS.items():
        if not include_rolling:
            rolling[label] = _insufficient("rolling returns not requested")
        else:
            rolling[label] = calculate_rolling_returns(series, years, step="daily")
    payload["rolling_returns"] = rolling
    return payload
