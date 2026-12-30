"""API tests for live comparisons and saved comparison CRUD."""

from __future__ import annotations

import uuid

from app.tests.conftest import make_token


def _create_two_funds(make_fund_with_history, **kwargs):
    fast = make_fund_with_history(scheme_name="Fast Growth Fund", daily_growth=0.0009, start_value=100, **kwargs)
    slow = make_fund_with_history(scheme_name="Slow Growth Fund", daily_growth=0.0002, start_value=100, **kwargs)
    return fast, slow


def test_compare_returns_verified_metrics_and_factual_highlights(client, make_fund_with_history):
    fast, slow = _create_two_funds(make_fund_with_history)
    response = client.post("/api/compare", json={"fund_ids": [str(fast.id), str(slow.id), str(fast.id)]})
    assert response.status_code == 422  # duplicates rejected by schema
    assert response.json()["error"]["code"] == "validation_error"

    response = client.post("/api/compare", json={"fund_ids": [str(slow.id), str(fast.id)]})
    assert response.status_code == 200
    body = response.json()
    assert [f["fund"]["id"] for f in body["funds"]] == [str(slow.id), str(fast.id)]
    assert body["source"] == "FundLens analytics engine"
    assert "not a recommendation" in body["disclaimer"]
    assert body["generated_at"]

    summary = body["funds"][0]["summary"]
    assert summary["status"] == "ok"
    assert summary["cagr_3y"] is not None
    assert summary["cagr_1y"] is not None
    assert summary["cagr_5y"] is None
    assert summary["volatility_3y"] is not None
    assert summary["sharpe_3y"] is not None
    assert summary["max_drawdown_3y"] is not None
    assert body["funds"][0]["metrics"]["windows"]["3Y"]["cagr"]["status"] == "ok"

    fast_3y = body["funds"][1]["summary"]["cagr_3y"]
    slow_3y = body["funds"][0]["summary"]["cagr_3y"]
    assert fast_3y > slow_3y

    highlights = body["highlights"]
    assert highlights["highest_3y_cagr"]["funds"][0]["fund_id"] == str(fast.id)
    assert highlights["lowest_3y_cagr"]["funds"][0]["fund_id"] == str(slow.id)
    assert highlights["highest_3y_cagr"]["value"] == fast_3y
    assert "not an investment recommendation" in highlights["highest_3y_cagr"]["basis"]
    # 5Y data is insufficient for both funds -> no 5Y highlight
    assert "highest_5y_cagr" not in highlights


def test_compare_validation_and_missing_funds(client, make_fund):
    fund = make_fund(scheme_name="Solo Fund")
    assert client.post("/api/compare", json={"fund_ids": [str(fund.id)]}).status_code == 422
    assert client.post("/api/compare", json={"fund_ids": []}).status_code == 422
    too_many = [str(make_fund(scheme_name=f"Fund {i}").id) for i in range(7)]
    assert client.post("/api/compare", json={"fund_ids": too_many}).status_code == 422

    missing = str(uuid.uuid4())
    response = client.post("/api/compare", json={"fund_ids": [str(fund.id), missing]})
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
    assert missing in response.json()["error"]["details"]["missing_fund_ids"]

    response = client.post("/api/compare", json={"fund_ids": ["not-a-uuid", str(fund.id)]})
    assert response.status_code == 422


def test_compare_fund_without_history_is_insufficient_not_error(client, make_fund, make_fund_with_history):
    empty = make_fund(scheme_name="No History Fund")
    full = make_fund_with_history(scheme_name="Full History Fund")
    response = client.post("/api/compare", json={"fund_ids": [str(empty.id), str(full.id)]})
    assert response.status_code == 200
    body = response.json()
    assert body["funds"][0]["summary"]["status"] == "insufficient_data"
    assert body["funds"][0]["metrics"]["windows"]["1Y"]["status"] == "insufficient_data"
    assert body["funds"][0]["metrics"]["windows"]["1Y"]["reason"]
    # only one fund has metrics for any window -> no comparative highlight
    assert body["highlights"] == {}


def test_saved_comparison_crud_and_ownership(client, auth_headers, auth_user, make_fund_with_history):
    fast, slow = _create_two_funds(make_fund_with_history)
    payload = {"name": "  My equity shortlist  ", "notes": "For learning", "fund_ids": [str(fast.id), str(slow.id)]}

    assert client.post("/api/comparisons", json=payload).status_code == 401

    created = client.post("/api/comparisons", headers=auth_headers, json=payload)
    assert created.status_code == 201
    saved = created.json()
    assert saved["name"] == "My equity shortlist"
    assert saved["notes"] == "For learning"
    assert saved["fund_ids"] == [str(fast.id), str(slow.id)]
    assert [f["scheme_name"] for f in saved["funds"]] == ["Fast Growth Fund", "Slow Growth Fund"]
    comparison_id = saved["id"]

    listing = client.get("/api/comparisons", headers=auth_headers).json()
    assert listing["total"] == 1 and listing["items"][0]["id"] == comparison_id
    assert listing["page"] == 1

    detail = client.get(f"/api/comparisons/{comparison_id}", headers=auth_headers)
    assert detail.status_code == 200
    detail_body = detail.json()
    assert detail_body["comparison"]["highlights"]["highest_3y_cagr"]["funds"][0]["fund_id"] == str(fast.id)
    assert len(detail_body["comparison"]["funds"]) == 2

    updated = client.patch(f"/api/comparisons/{comparison_id}", headers=auth_headers, json={"name": "Renamed", "notes": "Updated"})
    assert updated.status_code == 200
    assert updated.json()["name"] == "Renamed" and updated.json()["notes"] == "Updated"
    assert client.patch(f"/api/comparisons/{comparison_id}", headers=auth_headers, json={"name": "   "}).status_code == 422

    # another authenticated user cannot see/modify/delete it
    other_id = uuid.uuid4()
    other_headers = {"Authorization": f"Bearer {make_token(other_id)}"}
    from app.core.database import engine
    from sqlalchemy import text

    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO auth.users (id, email) VALUES (:id, :email)"),
            {"id": other_id, "email": "other@example.com"},
        )
    assert client.get("/api/comparisons", headers=other_headers).json()["total"] == 0
    assert client.get(f"/api/comparisons/{comparison_id}", headers=other_headers).status_code == 404
    assert client.patch(f"/api/comparisons/{comparison_id}", headers=other_headers, json={"name": "Stolen"}).status_code == 404
    assert client.delete(f"/api/comparisons/{comparison_id}", headers=other_headers).status_code == 404

    deleted = client.delete(f"/api/comparisons/{comparison_id}", headers=auth_headers)
    assert deleted.status_code == 200 and deleted.json() == {"deleted": True, "id": comparison_id}
    assert client.get(f"/api/comparisons/{comparison_id}", headers=auth_headers).status_code == 404
    assert client.get("/api/comparisons", headers=auth_headers).json()["total"] == 0


def test_saved_comparison_validation(client, auth_headers, make_fund):
    fund = make_fund(scheme_name="One Fund")
    missing = str(uuid.uuid4())

    assert client.post("/api/comparisons", headers=auth_headers, json={"name": "x", "fund_ids": [str(fund.id)]}).status_code == 422
    assert client.post("/api/comparisons", headers=auth_headers, json={"name": "   ", "fund_ids": [str(fund.id), str(make_fund(scheme_name="Two Fund").id)]}).status_code == 422
    dup = client.post("/api/comparisons", headers=auth_headers, json={"name": "dup", "fund_ids": [str(fund.id), str(fund.id)]})
    assert dup.status_code == 422
    missing_resp = client.post(
        "/api/comparisons",
        headers=auth_headers,
        json={"name": "Missing", "fund_ids": [str(fund.id), missing]},
    )
    assert missing_resp.status_code == 404
    assert missing in missing_resp.json()["error"]["details"]["missing_fund_ids"]
    assert client.get(f"/api/comparisons/{uuid.uuid4()}", headers=auth_headers).status_code == 404
    assert client.delete(f"/api/comparisons/{uuid.uuid4()}", headers=auth_headers).status_code == 404
