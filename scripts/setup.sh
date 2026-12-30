#!/usr/bin/env bash
# FundLens local development bootstrap (macOS / Linux).
# Usage: ./scripts/setup.sh [--skip-data]
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

SKIP_DATA=0
[ "${1:-}" = "--skip-data" ] && SKIP_DATA=1

PYTHON="${PYTHON:-python3}"
if [ ! -d .venv ]; then
  echo "==> Creating virtualenv .venv"
  "$PYTHON" -m venv .venv
fi
echo "==> Installing backend dependencies"
.venv/bin/python -m pip install --upgrade pip >/dev/null
.venv/bin/pip install -r backend/requirements.txt -r backend/requirements-dev.txt

echo "==> Installing frontend dependencies"
(cd frontend && npm install)

if [ ! -f backend/.env ]; then
  cp backend/.env.example backend/.env
  echo "==> Created backend/.env from template. Fill DATABASE_URL, ADMIN_API_KEY and (optionally) GROQ_API_KEY/GROQ_MODEL."
fi
if [ ! -f frontend/.env ]; then
  cp frontend/.env.example frontend/.env
  echo "==> Created frontend/.env from template. Fill VITE_SUPABASE_URL / VITE_SUPABASE_ANON_KEY."
fi

if command -v psql >/dev/null 2>&1; then
  PGPORT="${PGPORT:-5433}"
  if pg_isready -p "$PGPORT" >/dev/null 2>&1; then
    DB_EXISTS="$(psql -p "$PGPORT" -d postgres -tAc "select 1 from pg_database where datname='fundlens'" 2>/dev/null || true)"
    if [ "$DB_EXISTS" != "1" ]; then
      echo "==> Creating local database 'fundlens' on port $PGPORT"
      createdb -p "$PGPORT" fundlens
      psql -p "$PGPORT" -d fundlens -v ON_ERROR_STOP=1 -f database/local_bootstrap.sql
      psql -p "$PGPORT" -d fundlens -v ON_ERROR_STOP=1 -f database/schema.sql
      (cd backend && ../.venv/bin/alembic stamp head)
    else
      echo "==> Local database 'fundlens' already exists; applying Alembic migrations"
      (cd backend && ../.venv/bin/alembic upgrade head)
    fi
  else
    echo "!! PostgreSQL is not accepting connections on port $PGPORT; skipping schema setup."
    echo "   Start PostgreSQL (brew services start postgresql@18) or point backend/.env DATABASE_URL at Supabase,"
    echo "   then run: (cd backend && ../.venv/bin/alembic upgrade head)"
  fi
else
  echo "!! psql not found; skipping local database setup."
  echo "   For Supabase: set DATABASE_URL in backend/.env then run (cd backend && ../.venv/bin/alembic upgrade head)."
fi

if [ "$SKIP_DATA" = "0" ] && [ -f backend/.env ]; then
  echo "==> Ingesting AMFI fund master + watchlist NAV history (takes a few minutes)"
  (cd backend && ../.venv/bin/python -m app.data_pipeline.import_nav --mode all) || {
    echo "!! Ingestion failed or was skipped. Re-run later with:"
    echo "   (cd backend && ../.venv/bin/python -m app.data_pipeline.import_nav --mode all)"
  }
fi

cat <<'MSG'

Setup complete.

Run the app (two terminals):
  1) cd backend  && ../.venv/bin/python -m uvicorn app.main:app --reload --port 8000
  2) cd frontend && npm run dev

Seed AI knowledge documents (optional, requires ADMIN_API_KEY in backend/.env):
  curl -X POST http://127.0.0.1:8000/api/rag/documents/seed -H "X-Admin-Key: <ADMIN_API_KEY>"

Verify:
  .venv/bin/python scripts/health_check.py --api http://127.0.0.1:8000
  (cd backend && ../.venv/bin/python -m pytest)
  (cd frontend && npm test && npm run build)
MSG
