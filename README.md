# FundLens

**Mutual fund evidence, not advice.** FundLens is a full-stack analytics and AI-explanation platform for Indian mutual funds. It ingests real AMFI NAV data, computes risk/return analytics from scratch (CAGR, rolling returns, volatility, Sharpe ratio, maximum drawdown), compares 2–6 funds side by side with highlighted leaders, and explains every number in plain language through a guardrailed, citation-backed AI layer.

> Educational information only. Mutual fund investments are subject to market risks; past performance does not guarantee future results. FundLens does not provide personalised investment advice. Consult a SEBI-registered investment adviser before investing.

## What is implemented

| Area | Delivered |
|---|---|
| **Data pipeline** | AMFI fund master (~14k schemes), watchlist selection across 6 AMCs, daily NAV history ingestion, cleaning/validation, idempotent upserts, ingestion run logging, metric computation |
| **Analytics** | CAGR, period returns (1M/3M/6M/1Y/3Y/5Y), annualised volatility, Sharpe ratio, maximum drawdown, rolling 1Y/3Y return distributions (min/max/mean/median/percentiles/% positive), cached in `fund_metrics` |
| **Comparison** | 2–6 fund comparison API with deterministic highlights (highest/lowest CAGR, lowest volatility, highest Sharpe, smallest drawdown, best 1Y), saved comparisons with rename/delete |
| **AI layer** | Provider-agnostic LLM client (Groq / OpenAI, models only from env), RAG over curated SEBI/AMFI educational documents with pgvector cosine search, citation validation, input/output safety guardrails, optional-auth explanations, authenticated multi-turn chat, per-user and per-IP rate limiting |
| **API** | FastAPI REST API with OpenAPI docs, structured `{"error": {"code", "message", "details"}}` errors, health endpoint reporting DB and AI status, admin CSV import + metric refresh endpoints |
| **Auth** | Supabase Auth JWT validation (JWKS asymmetric + legacy HS256 fallback), `profiles` table with row-level security, profile update and account data deletion |
| **Frontend** | React 19 + Vite 7 + Tailwind CSS v4 single-page app: landing, login/register, dashboard, fund explorer, fund detail with charts and rolling-return panels, comparison workspace with CSV export, AI explainer/chat, saved comparisons, profile |
| **Database** | PostgreSQL + pgvector schema with RLS on all user data, applied to Supabase and reproducible via **Alembic** migrations |
| **Evaluation** | 55-question dataset across six categories + runner (`evaluation/evaluate.py`) + Markdown reporter (`evaluation/report.py`), persists results to `evaluation_results` |
| **Tests** | 170 backend pytest tests; 13 frontend Vitest tests; CI workflow covering backend tests, Alembic drift check, mock evaluation smoke, frontend tests and production build |
| **Ops** | Dockerfiles, `docker-compose.yml`, Render blueprint, Vercel config, health-check script, local setup scripts (bash + PowerShell) |

## Architecture

```
                    ┌────────────────────────┐
  Browser ────────▶ │ React SPA (Vite)       │
                    │ Vercel / nginx / dev   │
                    └──────────┬─────────────┘
                               │ /api (JWT from Supabase Auth)
                    ┌──────────▼─────────────┐
                    │ FastAPI backend        │
                    │  routers/services      │
                    │  ├─ Funds & metrics    │
                    │  ├─ Compare & saves    │
                    │  ├─ AI (explain/chat)  │
                    │  ├─ RAG (pgvector)     │
                    │  └─ Admin (CSV/import) │
                    └───┬──────────────┬─────┘
                        │              │
              ┌─────────▼────┐  ┌──────▼────────────┐
              │ PostgreSQL   │  │ LLM provider      │
              │ Supabase /   │  │ Groq or OpenAI    │
              │ local pgvec  │  │ (env-configured)  │
              └──────────────┘  └───────────────────┘
```

- **Pipeline**: `app.data_pipeline.import_nav` → fetch AMFI master + NAV history → validate/clean → upsert funds, NAV, ingestion runs → compute metrics into `fund_metrics`.
- **AI requests** pass through: auth/rate limit → input guardrail → fund context + verified metric payload + RAG passages → provider → output guardrail + citation validation → response with `sources`, `guardrail_triggered`, `latency_ms`.
- **Fill-in-the-blank safety**: provider/model names are never hardcoded; missing keys yield HTTP 503 `ai_not_configured` while all analytics features keep working.

## Tech stack

- **Backend**: Python 3.13/3.14, FastAPI, SQLAlchemy 2, Alembic, psycopg 3, pgvector, pandas, numpy, httpx, PyJWT, pypdf.
- **Frontend**: React 19, Vite 7, Tailwind CSS 4, Recharts 3, React Router 7, axios, Supabase JS, lucide-react.
- **Data**: PostgreSQL 17/18 + pgvector, AMFI NAV feeds.
- **Testing**: pytest, Vitest, Testing Library, jsdom.

## Quick start (local)

Prerequisites: Python 3.13+, Node 20+ (24 recommended), PostgreSQL 17/18 with pgvector for local database work.

```bash
# One-shot bootstrap (venv, deps, env templates, local schema, AMFI ingestion)
./scripts/setup.sh

# Run API + web together
./scripts/run_local.sh
# or separately:
cd backend  && ../.venv/bin/python -m uvicorn app.main:app --reload --port 8000
cd frontend && npm run dev
```

- Web: http://127.0.0.1:5173 · API: http://127.0.0.1:8000 · OpenAPI docs: http://127.0.0.1:8000/docs
- Windows: `.\scripts\setup.ps1` (see comments in the script for run commands).
- Verify a running stack: `.venv/bin/python scripts/health_check.py --api http://127.0.0.1:8000 --web http://127.0.0.1:5173`

### Local database

A plain PostgreSQL on port `5433` works for development:

```bash
createdb -p 5433 fundlens
psql -p 5433 -d fundlens -v ON_ERROR_STOP=1 -f database/local_bootstrap.sql  # auth stub + anon/authenticated roles
psql -p 5433 -d fundlens -v ON_ERROR_STOP=1 -f database/schema.sql
cd backend && ../.venv/bin/alembic stamp head
```

Or use Supabase and apply the migration: `cd backend && ../.venv/bin/alembic upgrade head`.

### Seed educational documents

```bash
curl -X POST http://127.0.0.1:8000/api/rag/documents/seed -H "X-Admin-Key: $ADMIN_API_KEY"
# Once OPENAI_API_KEY is set, embed chunks for semantic retrieval:
curl -X POST http://127.0.0.1:8000/api/rag/embed-pending -H "X-Admin-Key: $ADMIN_API_KEY"
```

### Ingestion

```bash
cd backend
../.venv/bin/python -m app.data_pipeline.import_nav --mode all   # master + watchlist history + metrics
../.venv/bin/python -m app.data_pipeline.import_nav --mode master       # fund master only
../.venv/bin/python -m app.data_pipeline.import_nav --mode history      # NAV history for watchlist funds
../.venv/bin/python -m app.data_pipeline.import_nav --mode csv --csv /path/file.csv  # simple scheme_code,date,nav CSV
```

## Configuration

Copy `backend/.env.example` → `backend/.env` and `frontend/.env.example` → `frontend/.env`.

| Backend variable | Purpose |
|---|---|
| `DATABASE_URL` | SQLAlchemy URL (`postgresql+psycopg://...`); local `fundlens` or Supabase pooler URL with `?sslmode=require` |
| `SUPABASE_URL` / `SUPABASE_JWT_SECRET` / `SUPABASE_JWT_AUDIENCE` | JWT verification (JWKS by default; secret only for legacy HS256 projects) |
| `ADMIN_API_KEY` | Required `X-Admin-Key` header for `/api/admin/*`, RAG document management, CSV import |
| `AI_PROVIDER` | `groq` or `openai` |
| `GROQ_API_KEY`, `GROQ_MODEL` / `OPENAI_API_KEY`, `OPENAI_MODEL` | Provider credentials and model ids (never hardcoded) |
| `OPENAI_API_KEY`, `OPENAI_EMBEDDING_MODEL`, `OPENAI_EMBEDDING_DIMENSIONS` | Embeddings for semantic RAG (optional; keyword fallback otherwise) |
| `AI_RATE_LIMIT_PER_MINUTE`, `AI_TIMEOUT_SECONDS`, `AI_MAX_TOKENS`, `AI_TEMPERATURE` | AI controls |
| `CORS_ORIGINS`, `ENVIRONMENT`, `LOG_LEVEL`, `ENABLE_DOCS` | Runtime configuration |

| Frontend variable | Purpose |
|---|---|
| `VITE_API_BASE_URL` | Backend origin in production; empty uses same-origin `/api` (dev proxy or nginx) |
| `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` | Supabase browser auth; when omitted the app offers a read-only/explain experience |
| `VITE_DEV_ACCESS_TOKEN` | Local-only short-lived token for testing authenticated screens without Supabase |

## Testing & evaluation

```bash
cd backend && ../.venv/bin/python -m pytest          # 170 tests (needs local PostgreSQL on :5433)
cd frontend && npm test && npm run build             # 13 tests + production build
.venv/bin/python evaluation/evaluate.py --mock --limit 10   # harness/guardrail plumbing check
.venv/bin/python evaluation/evaluate.py --mock              # full 55-case mock plumbing run
.venv/bin/python evaluation/evaluate.py                     # real provider run (requires keys + seeded docs)
.venv/bin/python evaluation/report.py evaluation/reports/latest.json --out evaluation/reports/report.md
```

The mock mode uses a deterministic echo provider and validates plumbing/guardrails only; it is **not** a measure of model quality. See [docs/evaluation.md](docs/evaluation.md).

## Documentation

- [docs/architecture.md](docs/architecture.md) — components, request flows, design decisions
- [docs/api.md](docs/api.md) — endpoint reference with examples
- [docs/database.md](docs/database.md) — schema, RLS model, migrations
- [docs/ai-safety.md](docs/ai-safety.md) — guardrails, prompting, citations, limitations
- [docs/evaluation.md](docs/evaluation.md) — evaluation dataset, scoring, running real evaluations
- [docs/deployment.md](docs/deployment.md) — Supabase/Render/Vercel runbook and Docker
- [DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) — what is verified, what is pending and why

## Project structure

```
backend/
  app/
    api/            # FastAPI routers (health, funds, comparison, ai, rag, admin, auth)
    core/           # database session, security, rate limiting, logging, errors
    data_pipeline/  # AMFI fetch, clean, validate, import, watchlist, knowledge seed
    models/         # SQLAlchemy models
    providers/      # LLM provider abstraction + registry (Groq/OpenAI/mock)
    repositories/   # data access
    schemas/        # Pydantic request/response models
    services/       # analytics, metrics, comparison, RAG, embeddings, AI, safety
    tests/          # pytest suite
  alembic/          # migration environment + initial migration
database/           # schema.sql, local_bootstrap.sql
evaluation/         # dataset.json, evaluate.py, report.py, reports/
frontend/           # React SPA (src/lib, context, components, pages, test)
scripts/            # setup.sh, setup.ps1, run_local.sh, health_check.py
docs/               # detailed documentation
```

## Methodology notes

- CAGR uses a 365-day year; volatility and Sharpe use 252 trading days and a 6.5% annual risk-free rate (configurable).
- Metrics are stored as decimal fractions; the UI formats percentages.
- Missing history is never estimated: insufficient windows report an explicit `insufficient_data` status/reason and render as dashes.
- NAV history reflects published NAVs and does not by itself capture expense ratio, exit load, taxes, portfolio holdings or fund-manager changes.

## Disclaimer

FundLens is an educational analytics project. It is not a SEBI-registered investment adviser, does not recommend buying/selling/holding any scheme, and does not guarantee returns. Verify scheme details in the official AMFI/AMC documents before investing.
