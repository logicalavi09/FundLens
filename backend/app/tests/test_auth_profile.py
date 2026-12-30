"""Authentication, profile and admin-key tests."""

from __future__ import annotations

import uuid

from app.tests.conftest import TEST_JWT_SECRET, make_token


def test_protected_routes_require_token(client):
    for method, path in [("get", "/api/auth/me"), ("get", "/api/comparisons"), ("post", "/api/ai/chat"), ("get", "/api/ai/chat/conversations")]:
        response = getattr(client, method)(path, **({"json": {"message": "hi"}} if method == "post" else {}))
        assert response.status_code == 401, path
        assert response.json()["error"]["code"] == "missing_token"


def test_invalid_expired_and_wrong_claim_tokens_are_rejected(client):
    garbage = client.get("/api/auth/me", headers={"Authorization": "Bearer not.a.jwt"})
    assert garbage.status_code == 401 and garbage.json()["error"]["code"] == "invalid_token"

    expired = make_token(uuid.uuid4(), expires_in_seconds=-60)
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401 and response.json()["error"]["code"] == "token_expired"

    wrong_secret = make_token(uuid.uuid4(), secret="another-secret-value-that-is-at-least-32-bytes-long")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {wrong_secret}"}).status_code == 401

    anon_role = make_token(uuid.uuid4(), role="anon")
    response = client.get("/api/auth/me", headers={"Authorization": f"Bearer {anon_role}"})
    assert response.status_code == 401 and response.json()["error"]["code"] == "invalid_token"

    wrong_audience = make_token(uuid.uuid4(), audience="other-audience")
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {wrong_audience}"}).status_code == 401

    unsigned = make_token(uuid.uuid4())
    header, payload, _signature = unsigned.split(".")
    tampered = f"{header}.{payload}.AAAA"
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401


def test_me_creates_profile_from_token_claims(client, auth_user, auth_headers):
    user_id = auth_user
    response = client.get("/api/auth/me", headers=auth_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(user_id)
    assert body["email"] == "tester@example.com"
    assert body["display_name"] == "Test User" or body["display_name"] == "tester"
    assert body["created_at"]

    again = client.get("/api/auth/me", headers=auth_headers)
    assert again.status_code == 200 and again.json()["id"] == str(user_id)


def test_update_profile_display_name(client, auth_headers):
    response = client.patch("/api/auth/me", headers=auth_headers, json={"display_name": "  Asha Rao  "})
    assert response.status_code == 200
    assert response.json()["display_name"] == "Asha Rao"

    blank = client.patch("/api/auth/me", headers=auth_headers, json={"display_name": "   "})
    assert blank.status_code == 422
    too_long = client.patch("/api/auth/me", headers=auth_headers, json={"display_name": "x" * 100})
    assert too_long.status_code == 422


def test_delete_account_removes_user_data(client, auth_headers, auth_user, make_fund):
    fund_ids = [
        str(make_fund(scheme_name="Deletable Fund").id),
        str(make_fund(scheme_name="Deletable Fund 2").id),
    ]
    saved = client.post(
        "/api/comparisons",
        headers=auth_headers,
        json={"name": "My comparison", "fund_ids": fund_ids},
    )
    assert saved.status_code == 201
    assert client.get("/api/auth/me", headers=auth_headers).status_code == 200

    deleted = client.delete("/api/auth/me", headers=auth_headers)
    assert deleted.status_code == 200 and deleted.json() == {"deleted": True, "id": str(auth_user)}

    # app data is gone but the Supabase auth identity (simulated) can sign in again
    from app.core.database import SessionLocal
    from app.models.comparison import ChatHistory, Comparison
    from app.models.user import Profile

    with SessionLocal() as db:
        assert db.query(Comparison).count() == 0
        assert db.query(ChatHistory).count() == 0
        assert db.get(Profile, auth_user) is None

    fresh = client.get("/api/auth/me", headers=auth_headers)
    assert fresh.status_code == 200 and fresh.json()["display_name"] == "tester"
    assert client.get("/api/comparisons", headers=auth_headers).json()["total"] == 0


def test_admin_key_required(client, admin_headers):
    no_key = client.get("/api/admin/ingestion-runs")
    assert no_key.status_code == 403 and no_key.json()["error"]["code"] == "invalid_admin_key"

    wrong = client.get("/api/admin/ingestion-runs", headers={"X-Admin-Key": "nope"})
    assert wrong.status_code == 403

    ok = client.get("/api/admin/ingestion-runs", headers=admin_headers)
    assert ok.status_code == 200 and ok.json() == {"items": []}

    assert client.post("/api/admin/refresh-metrics").status_code == 403
    assert client.get("/api/rag/documents").status_code == 403
    assert client.get("/api/rag/documents", headers=admin_headers).status_code == 200


def test_token_signed_with_test_secret_still_valid(client, auth_headers):
    # sanity check that the fixture secret matches the configured verification secret
    assert TEST_JWT_SECRET == "fundlens-test-jwt-secret-please-do-not-use-in-production"
    assert client.get("/api/auth/me", headers=auth_headers).status_code == 200
