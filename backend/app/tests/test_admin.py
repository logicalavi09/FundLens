"""Tests for admin endpoints: CSV fallback import, metrics refresh, ingestion runs."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from app.core.database import SessionLocal
from app.models.comparison import IngestionRun
from app.repositories.fund_repository import FundRepository


def _simple_csv(code: int = 777001, days: int = 60) -> str:
    rows = ["scheme_code,date,nav"]
    today = date.today()
    value = 10.0
    for i in range(days):
        d = today - timedelta(days=days - i)
        value = round(value * 1.001, 4)
        rows.append(f"{code},{d.isoformat()},{value}")
    return "\n".join(rows) + "\n"


def test_admin_import_csv_creates_funds_nav_and_metrics(client, admin_headers):
    csv_text = _simple_csv(code=777001, days=60)
    response = client.post(
        "/api/admin/import-csv",
        headers=admin_headers,
        files={"file": ("simple_nav.csv", csv_text.encode(), "text/csv")},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "success"
    assert body["filename"] == "simple_nav.csv"
    result = body["result"]
    assert result["format"] == "nav_history"
    assert "master" not in result
    assert result["history"]["rows_inserted"] == 60
    assert result["metrics"]["computed"] == 1

    with SessionLocal() as db:
        repo = FundRepository(db)
        fund = repo.get_by_scheme_code(777001)
        assert fund is not None
        assert fund.scheme_name == "Scheme 777001"
        assert fund.data_source == "CSV:simple_nav.csv"
        assert fund.nav_points == 60
        assert fund.history_start_date == date.today() - timedelta(days=60)

        metrics = client.get(f"/api/funds/{fund.id}/metrics").json()
        assert metrics["cached"] is True  # computed during import and served from cache
        assert metrics["metrics"]["status"] == "ok"
        assert metrics["metrics"]["windows"]["1Y"]["status"] == "insufficient_data"

        detail = client.get(f"/api/funds/{fund.id}").json()
        assert detail["nav_points"] == 60
        nav = client.get(f"/api/funds/{fund.id}/nav").json()
        assert nav["count"] == 60 and nav["items"][0]["date"] == (date.today() - timedelta(days=60)).isoformat()


def test_admin_import_csv_accepts_amfi_master_format(client, admin_headers):
    master = (
        "Open Ended Schemes(Equity Scheme - Large Cap Fund)\n\n"
        "Test Mutual Fund\n"
        "Scheme Code;Scheme Name;ISIN Div Payout/ ISIN Growth;ISIN Div Reinvestment;Net Asset Value;Date;Plan;Option\n"
        "888001;Alpha Bluechip Fund - Direct Plan - Growth;INF888G01;INF888R01;55.1234;29-Dec-2026;Direct;Growth\n"
        "888002;Alpha Bluechip Fund - Regular Plan - IDCW;INF888G02;-;22.5000;29-Dec-2026;Regular;IDCW Payout\n"
    )
    response = client.post(
        "/api/admin/import-csv",
        headers=admin_headers,
        files={"file": ("NAVAll.txt", master.encode(), "text/plain")},
    )
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["format"] == "amfi_master"
    assert result["master"]["funds_created"] == 2
    assert result["history"]["rows_inserted"] == 2

    listing = client.get("/api/funds", params={"search": "Alpha Bluechip"}).json()
    assert listing["total"] == 2
    by_code = {item["scheme_code"]: item for item in listing["items"]}
    assert by_code[888001]["category"] == "Large Cap Fund"
    assert by_code[888001]["latest_nav"] == 55.1234
    assert by_code[888001]["latest_nav_date"] == "2026-12-29"
    assert by_code[888001]["plan"] == "Direct" and by_code[888001]["option"] == "Growth"
    assert by_code[888002]["plan"] == "Regular" and by_code[888002]["is_growth"] is False


def test_admin_import_csv_requires_admin_and_valid_file(client, admin_headers, auth_headers):
    csv_bytes = _simple_csv(code=777002, days=5).encode()
    assert client.post("/api/admin/import-csv", files={"file": ("x.csv", csv_bytes, "text/csv")}).status_code == 403
    assert client.post("/api/admin/import-csv", headers=auth_headers, files={"file": ("x.csv", csv_bytes, "text/csv")}).status_code == 403

    empty = client.post("/api/admin/import-csv", headers=admin_headers, files={"file": ("empty.csv", b"  \n", "text/csv")})
    assert empty.status_code == 422 and empty.json()["error"]["code"] == "validation_error"

    garbage = client.post(
        "/api/admin/import-csv",
        headers=admin_headers,
        files={"file": ("garbage.csv", b"nothing,useful\nhere,at,all\n", "text/csv")},
    )
    assert garbage.status_code == 200
    assert garbage.json()["status"] == "empty"
    assert client.get("/api/funds").json()["total"] == 0


def test_admin_refresh_metrics_and_ingestion_runs(client, admin_headers, make_fund, make_fund_with_history):
    a = make_fund_with_history(scheme_name="Refresh A")
    b = make_fund_with_history(scheme_name="Refresh B")
    empty = make_fund(scheme_name="No History")

    all_response = client.post("/api/admin/refresh-metrics", headers=admin_headers)
    assert all_response.status_code == 200
    assert all_response.json() == {"funds_checked": 2, "computed": 2, "insufficient": 0}

    subset = client.post(
        "/api/admin/refresh-metrics",
        headers=admin_headers,
        json={"fund_ids": [str(a.id), str(empty.id)]},
    ).json()
    assert subset == {"funds_checked": 2, "computed": 1, "insufficient": 1}

    with SessionLocal() as db:
        db.add(
            IngestionRun(
                source="AMFI",
                mode="historical",
                status="success",
                finished_at=datetime.now(timezone.utc),
                funds_touched=60,
                rows_inserted=73877,
                rows_updated=0,
                rows_skipped=0,
                details={"amcs": ["HDFC Mutual Fund"]},
            )
        )
        db.commit()

    runs = client.get("/api/admin/ingestion-runs", headers=admin_headers).json()
    assert len(runs["items"]) == 1
    run = runs["items"][0]
    assert run["source"] == "AMFI" and run["status"] == "success" and run["funds_touched"] == 60
    assert run["rows_inserted"] == 73877
    assert run["details"]["amcs"] == ["HDFC Mutual Fund"]
    assert runs["items"][0]["id"]
    assert client.get("/api/admin/ingestion-runs", params={"limit": 0}, headers=admin_headers).status_code == 422
    assert client.get("/api/admin/ingestion-runs").status_code == 403
