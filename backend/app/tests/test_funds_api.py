"""API tests for health, fund explorer and analytics endpoints."""

from __future__ import annotations

import uuid
from datetime import date, timedelta

from app.tests.conftest import build_series


def test_health_reports_database_and_ai_configuration(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"]["status"] == "ok"
    assert body["ai"]["configured"] is False
    assert "GROQ_API_KEY" in body["ai"]["missing_config"]
    assert body["embeddings"]["configured"] is False
    assert response.headers["X-Request-ID"]
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"


def test_root_endpoint(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["health"] == "/api/health"


def test_list_funds_search_filter_sort_and_pagination(client, make_fund, add_history):
    f1 = make_fund(scheme_name="Alpha Equity Growth Fund", amc_name="Alpha AMC", category="Equity Scheme - Large Cap Fund", plan="Direct")
    make_fund(scheme_name="Beta Debt Income Fund", amc_name="Beta AMC", category="Debt Scheme - Liquid Fund", plan="Regular")
    f3 = make_fund(scheme_name="Gamma Equity Growth Fund", amc_name="Gamma AMC", plan="Direct")
    add_history(f3.id, build_series(days=30))
    make_fund(scheme_name="Delta Index Fund", amc_name="Delta AMC", plan="Direct")

    # search by name
    body = client.get("/api/funds", params={"search": "alpha"}).json()
    assert body["total"] == 1 and body["items"][0]["id"] == str(f1.id)

    # search by scheme code
    body = client.get("/api/funds", params={"search": str(f3.scheme_code)}).json()
    assert body["total"] == 1 and body["items"][0]["scheme_code"] == f3.scheme_code

    # category / amc / plan filters
    body = client.get("/api/funds", params={"category": "Debt Scheme - Liquid Fund"}).json()
    assert body["total"] == 1 and body["items"][0]["scheme_name"].startswith("Beta")
    body = client.get("/api/funds", params={"amc": "Gamma AMC"}).json()
    assert body["total"] == 1 and body["items"][0]["id"] == str(f3.id)
    body = client.get("/api/funds", params={"plan": "Regular"}).json()
    assert body["total"] == 1

    # has_history filter
    body = client.get("/api/funds", params={"has_history": True}).json()
    assert body["total"] == 1 and body["items"][0]["id"] == str(f3.id)
    body = client.get("/api/funds", params={"has_history": False}).json()
    assert body["total"] == 3

    # pagination
    body = client.get("/api/funds", params={"page": 1, "page_size": 2}).json()
    assert body["total"] == 4 and body["pages"] == 2 and len(body["items"]) == 2
    names_page1 = [item["scheme_name"] for item in body["items"]]
    assert names_page1 == sorted(names_page1)
    page2 = client.get("/api/funds", params={"page": 2, "page_size": 2}).json()
    assert len(page2["items"]) == 2
    assert set(names_page1).isdisjoint({item["scheme_name"] for item in page2["items"]})

    # sorting by nav_points puts the fund with history first
    body = client.get("/api/funds", params={"sort": "nav_points"}).json()
    assert body["items"][0]["id"] == str(f3.id)

    # LIKE wildcard in search is escaped (no accidental match-all)
    body = client.get("/api/funds", params={"search": "%"}).json()
    assert body["total"] == 0

    # validation errors
    assert client.get("/api/funds", params={"page_size": 0}).status_code == 422
    bad = client.get("/api/funds", params={"sort": "bogus"})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "validation_error"


def test_filters_endpoint(client, make_fund):
    make_fund(scheme_name="Zeta Fund", amc_name="Zeta AMC", category="Hybrid Scheme - Balanced")
    body = client.get("/api/funds/filters").json()
    assert "Zeta AMC" in body["amcs"]
    assert "Hybrid Scheme - Balanced" in body["categories"]
    assert set(body["plans"]) <= {"Direct", "Regular"}
    assert body["stats"]["total_funds"] == 1
    assert body["stats"]["funds_with_history"] == 0


def test_get_fund_detail_and_not_found(client, make_fund):
    fund = make_fund(scheme_name="Detail Fund", latest_nav=123.45, latest_nav_date=date(2026, 12, 29))
    response = client.get(f"/api/funds/{fund.id}")
    assert response.status_code == 200
    body = response.json()
    assert body["scheme_name"] == "Detail Fund"
    assert body["latest_nav"] == 123.45
    assert body["latest_nav_date"] == "2026-12-29"
    assert body["scheme_code"] == fund.scheme_code

    missing = client.get(f"/api/funds/{uuid.uuid4()}")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"

    malformed = client.get("/api/funds/not-a-uuid")
    assert malformed.status_code == 422


def test_nav_history_endpoint_filters_and_validates(client, make_fund, add_history):
    fund = make_fund(scheme_name="NAV Fund")
    series = build_series(days=100)
    add_history(fund.id, series)

    body = client.get(f"/api/funds/{fund.id}/nav").json()
    assert body["count"] == len(series)
    assert body["items"][0]["date"] == series[0][0].isoformat()
    assert body["items"][-1]["nav"] == series[-1][1]
    assert body["source"] == "AMFI"

    start = series[10][0].isoformat()
    end = series[20][0].isoformat()
    sliced = client.get(f"/api/funds/{fund.id}/nav", params={"start_date": start, "end_date": end}).json()
    assert sliced["count"] == 11
    assert sliced["start_date"] == start and sliced["end_date"] == end

    bad_range = client.get(f"/api/funds/{fund.id}/nav", params={"start_date": end, "start_end": start, "end_date": start})
    assert bad_range.status_code == 422
    assert bad_range.json()["error"]["code"] == "validation_error"

    limited = client.get(f"/api/funds/{fund.id}/nav", params={"max_points": 10}).json()
    assert len(limited["items"]) == 10 and limited["count"] == len(series)
    assert limited["items"][-1]["nav"] == series[-1][1]


def test_metrics_endpoint_computes_and_caches(client, make_fund_with_history, make_fund):
    fund = make_fund_with_history(scheme_name="Metrics Fund", daily_growth=0.0005)
    first = client.get(f"/api/funds/{fund.id}/metrics")
    assert first.status_code == 200
    body = first.json()
    assert body["source"] == "backend-analytics-engine"
    assert body["cached"] is False
    metrics = body["metrics"]
    assert metrics["status"] == "ok"
    assert metrics["windows"]["1Y"]["status"] == "ok"
    assert metrics["windows"]["3Y"]["status"] == "ok"
    assert metrics["windows"]["3Y"]["cagr"]["status"] == "ok"
    assert metrics["windows"]["3Y"]["cagr"]["value"] > 0
    assert metrics["windows"]["5Y"]["status"] == "insufficient_data"
    assert "reason" in metrics["windows"]["5Y"]
    assert metrics["rolling_returns"]["3Y"]["status"] == "ok"
    assert metrics["methodology"]["risk_free_rate_annual"] == 0.065
    assert body["computed_at"] is not None

    second = client.get(f"/api/funds/{fund.id}/metrics").json()
    assert second["cached"] is True

    refreshed = client.get(f"/api/funds/{fund.id}/metrics", params={"refresh": True}).json()
    assert refreshed["cached"] is False

    # fund without history returns explicit insufficient_data (not an error)
    empty = make_fund(scheme_name="Empty Metrics Fund")
    empty_body = client.get(f"/api/funds/{empty.id}/metrics").json()
    assert empty_body["metrics"]["status"] == "insufficient_data"
    assert empty_body["cached"] is False
    assert empty_body["metrics"]["windows"]["1Y"]["status"] == "insufficient_data"


def test_metrics_recompute_after_new_nav_data(client, make_fund, add_history):
    fund = make_fund(scheme_name="Growing History Fund")
    add_history(fund.id, build_series(days=40, end_date=date.today() - timedelta(days=2)))
    first = client.get(f"/api/funds/{fund.id}/metrics").json()
    assert first["metrics"]["data_points"] == len(build_series(days=40, end_date=date.today() - timedelta(days=2)))
    assert first["metrics"]["windows"]["1Y"]["status"] == "insufficient_data"

    more = build_series(days=400)
    add_history(fund.id, more)
    second = client.get(f"/api/funds/{fund.id}/metrics").json()
    assert second["cached"] is False
    assert second["metrics"]["windows"]["1Y"]["cagr"]["status"] == "ok"
