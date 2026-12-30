"""Shared pytest fixtures.

Environment is configured BEFORE importing any `app.*` module so the engine and
settings point at an isolated PostgreSQL test database (`fundlens_test`).
Tests require a local PostgreSQL 16+ server with pgvector (see README).
"""

from __future__ import annotations

import itertools
import os
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable

import jwt
import psycopg
import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
TEST_ADMIN_DATABASE_URL = os.environ.get("TEST_ADMIN_DATABASE_URL", "postgresql://localhost:5433/postgres")
TEST_DB_NAME = os.environ.get("TEST_DB_NAME", "fundlens_test")
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", f"postgresql+psycopg://localhost:5433/{TEST_DB_NAME}")
TEST_JWT_SECRET = "fundlens-test-jwt-secret-please-do-not-use-in-production"
TEST_ADMIN_API_KEY = "fundlens-test-admin-key"

os.environ["ENVIRONMENT"] = "test"
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ["SUPABASE_JWT_SECRET"] = TEST_JWT_SECRET
os.environ["SUPABASE_URL"] = ""
os.environ["SUPABASE_JWT_AUDIENCE"] = "authenticated"
os.environ["ADMIN_API_KEY"] = TEST_ADMIN_API_KEY
os.environ["AI_PROVIDER"] = "groq"
os.environ["GROQ_API_KEY"] = ""
os.environ["GROQ_MODEL"] = ""
os.environ["OPENAI_API_KEY"] = ""
os.environ["OPENAI_MODEL"] = ""
os.environ["AI_RATE_LIMIT_PER_MINUTE"] = "1000"
os.environ["ENABLE_DOCS"] = "false"
os.environ["LOG_LEVEL"] = "WARNING"
os.environ["DB_ECHO"] = "false"
os.environ["CORS_ORIGINS"] = "http://localhost:5173"

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.database import SessionLocal, engine  # noqa: E402
from app.core.rate_limit import ai_rate_limiter  # noqa: E402
from app.main import app  # noqa: E402
from app.models.fund import MutualFund, NavHistory  # noqa: E402


def _psycopg_dsn(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://")


@pytest.fixture(scope="session", autouse=True)
def _database():
    admin_dsn = _psycopg_dsn(TEST_ADMIN_DATABASE_URL)
    try:
        with psycopg.connect(admin_dsn, autocommit=True) as conn:
            for role in ("anon", "authenticated"):
                conn.execute(
                    f"DO $$ BEGIN CREATE ROLE {role} NOLOGIN; EXCEPTION WHEN duplicate_object THEN NULL; END $$;"
                )
            conn.execute(f'DROP DATABASE IF EXISTS "{TEST_DB_NAME}" WITH (FORCE)')
            conn.execute(f'CREATE DATABASE "{TEST_DB_NAME}"')
    except psycopg.OperationalError as exc:  # pragma: no cover - environment issue
        pytest.exit(
            f"Cannot prepare PostgreSQL test database at {TEST_ADMIN_DATABASE_URL}: {exc}. "
            "Start PostgreSQL and set TEST_ADMIN_DATABASE_URL / TEST_DATABASE_URL if your server differs.",
            returncode=3,
        )
    dsn = _psycopg_dsn(TEST_DATABASE_URL)
    bootstrap_sql = (REPO_ROOT / "database" / "local_bootstrap.sql").read_text(encoding="utf-8")
    schema_sql = (REPO_ROOT / "database" / "schema.sql").read_text(encoding="utf-8")
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute(bootstrap_sql)
        conn.execute(schema_sql)
    yield


_MUTABLE_TABLES = (
    "comparison_funds, comparisons, chat_history, document_chunks, knowledge_documents, "
    "fund_metrics, nav_history, mutual_funds, ingestion_runs, evaluation_results, profiles, auth.users"
)


@pytest.fixture(autouse=True)
def _clean_state(_database):
    ai_rate_limiter.reset()
    yield
    ai_rate_limiter.reset()
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {_MUTABLE_TABLES} RESTART IDENTITY CASCADE"))


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def make_token(
    subject: str | uuid.UUID,
    *,
    secret: str = TEST_JWT_SECRET,
    role: str = "authenticated",
    audience: str = "authenticated",
    email: str = "tester@example.com",
    expires_in_seconds: int = 3600,
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(subject),
        "role": role,
        "aud": audience,
        "email": email,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=expires_in_seconds)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


@pytest.fixture
def user_id() -> uuid.UUID:
    return uuid.uuid4()


@pytest.fixture
def auth_user(user_id: uuid.UUID) -> uuid.UUID:
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO auth.users (id, email, raw_user_meta_data) VALUES (:id, :email, :meta) "
                "ON CONFLICT (id) DO NOTHING"
            ),
            {"id": user_id, "email": "tester@example.com", "meta": '{"full_name": "Test User"}'},
        )
    return user_id


@pytest.fixture
def auth_headers(auth_user: uuid.UUID) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_token(auth_user)}"}


@pytest.fixture
def admin_headers() -> dict[str, str]:
    return {"X-Admin-Key": TEST_ADMIN_API_KEY}


class FakeEmbeddings:
    """Deterministic 1536-dim embeddings keyed on simple keywords (tests only)."""

    model = "fake-embedding-model"
    dimensions = 1536

    def __init__(self, settings=None, keywords: tuple[str, ...] = ("volatility", "drawdown", "cagr", "expense ratio")):
        self.keywords = keywords
        self.calls: list[list[str]] = []

    @property
    def is_configured(self) -> bool:
        return True

    def require_configured(self) -> None:
        return None

    async def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dimensions
            low = (text or "").lower()
            index = len(self.keywords) + 1 + (sum(ord(c) for c in low) % 1000)
            for i, keyword in enumerate(self.keywords):
                if keyword in low:
                    index = i
                    break
            vec[index] = 1.0
            vectors.append(vec)
        return vectors


_counter = itertools.count(1)


@pytest.fixture
def make_fund() -> Callable[..., MutualFund]:
    def _make(
        *,
        scheme_code: int | None = None,
        scheme_name: str | None = None,
        amc_name: str = "Test Mutual Fund",
        category: str | None = "Equity Scheme - Large Cap Fund",
        plan: str = "Direct",
        option: str = "Growth",
        latest_nav: float | None = 100.0,
        latest_nav_date: date | None = None,
        nav_points: int = 0,
        **extra,
    ) -> MutualFund:
        n = next(_counter)
        code = scheme_code if scheme_code is not None else 900000 + n
        scheme_name = scheme_name or f"Test {plan} {option} Large Cap Fund {n}"
        with SessionLocal() as db:
            fund = MutualFund(
                scheme_code=code,
                scheme_name=scheme_name,
                fund_name=extra.pop("fund_name", scheme_name),
                amc_name=amc_name,
                category=category,
                plan=plan,
                option=option,
                is_growth=option.lower() == "growth",
                latest_nav=latest_nav,
                latest_nav_date=latest_nav_date or date.today(),
                nav_points=nav_points,
                **extra,
            )
            db.add(fund)
            db.commit()
            db.refresh(fund)
            db.expunge(fund)
            return fund

    return _make


@pytest.fixture
def add_history() -> Callable[[uuid.UUID, Iterable[tuple[date, float]]], int]:
    def _add(fund_id: uuid.UUID, series: Iterable[tuple[date, float]]) -> int:
        rows = [(d, v) for d, v in series]
        if not rows:
            return 0
        params = [{"fund_id": fund_id, "nav_date": d, "nav": v, "source": "AMFI"} for d, v in rows]
        with SessionLocal() as db:
            db.execute(
                text(
                    "INSERT INTO nav_history (fund_id, nav_date, nav, source) VALUES (:fund_id, :nav_date, :nav, :source) "
                    "ON CONFLICT (fund_id, nav_date) DO NOTHING"
                ),
                params,
            )
            count, start_date, end_date = db.execute(
                text(
                    "SELECT count(*), min(nav_date), max(nav_date) FROM nav_history WHERE fund_id = :id"
                ),
                {"id": fund_id},
            ).one()
            latest = db.execute(
                text("SELECT nav FROM nav_history WHERE fund_id = :id AND nav_date = :d"),
                {"id": fund_id, "d": end_date},
            ).scalar()
            db.execute(
                text(
                    "UPDATE mutual_funds SET nav_points = :n, history_start_date = :s, history_end_date = :e, "
                    "latest_nav = :ln, latest_nav_date = :ld WHERE id = :id"
                ),
                {"n": count, "s": start_date, "e": end_date, "ln": latest, "ld": end_date, "id": fund_id},
            )
            db.commit()
        return len(rows)

    return _add


def build_series(
    days: int = 1300,
    *,
    start_value: float = 100.0,
    daily_growth: float = 0.0005,
    end_date: date | None = None,
) -> list[tuple[date, float]]:
    end = end_date or date.today()
    start = end - timedelta(days=days - 1)
    series: list[tuple[date, float]] = []
    value = start_value
    for i in range(days):
        d = start + timedelta(days=i)
        if d.weekday() < 5:  # business days only
            value = round(value * (1 + daily_growth), 4)
            series.append((d, value))
    return series


@pytest.fixture
def make_fund_with_history(make_fund, add_history) -> Callable[..., MutualFund]:
    def _make(
        *,
        days: int = 1300,
        start_value: float = 100.0,
        daily_growth: float = 0.0005,
        **fund_kwargs,
    ) -> MutualFund:
        fund = make_fund(**fund_kwargs)
        series = build_series(days=days, start_value=start_value, daily_growth=daily_growth)
        add_history(fund.id, series)
        with SessionLocal() as db:
            fresh = db.get(MutualFund, fund.id)
            db.refresh(fresh)
            db.expunge(fresh)
            return fresh

    return _make
