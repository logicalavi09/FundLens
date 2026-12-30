# Development status

_Last updated: 2026-12-30_

## Summary

FundLens is implemented end to end and verified locally: AMFI fund master and NAV data are ingested, analytics and comparison APIs are live, the React SPA builds and runs against the API, the Alembic migration reproduces the schema (including RLS and pgvector HNSW index), and the test suites pass. Remaining items are environment-dependent: a real-LLM evaluation needs API keys, the live Supabase runtime connection string is not set in `backend/.env`, and cloud deployment configs are written but not yet applied to Render/Vercel.

## Phase status

| # | Area | Status | Evidence / notes |
|---|---|---|---|
| 1 | Repository structure, configuration, logging, error envelope | ✅ Done | FastAPI app factory, `Settings`, structured request logging, `{"error": {...}}` handlers |
| 2 | Database schema (tables, indexes, RLS, grants, pgvector) | ✅ Done | `database/schema.sql`, applied to Supabase project; 17 policies, 11 RLS-enabled tables |
| 3 | SQLAlchemy models | ✅ Done | `app/models/{fund,user,comparison}.py`; HNSW index on `document_chunks.embedding` |
| 4 | Alembic migrations | ✅ Done | `0185bd1ab459_initial_schema.py` + `7c2f9e1a4b6d` (reconciles schema.sql indexes/partial DESC indexes, missing filter indexes and `profiles.display_name` varchar(80)). Both fresh bootstrap paths (Alembic-only and schema.sql→stamp) yield `alembic check` → "No new upgrade operations detected."; new migration applied to Supabase |
| 5 | Auth (Supabase JWKS/HS256, profiles, admin key) | ✅ Done | Backend tests in `test_auth_profile.py`, `test_admin.py`; frontend auth context and login/register/profile pages |
| 6 | AMFI ingestion pipeline | ✅ Done | 6 AMCs, 60 watchlist funds, 14,314 master schemes, 73,877 NAV rows, 60 metric rows; NAV range 2021-12-30 → 2026-12-29 |
| 7 | Analytics engine | ✅ Done | CAGR, period returns, volatility, Sharpe, max drawdown, rolling 1Y/3Y distributions; insufficient-data never estimated |
| 8 | Funds API | ✅ Done | List/filter/search (incl. scheme code), filters/facets, detail, NAV, metrics; verified live |
| 9 | Comparison API + saved comparisons | ✅ Done | 2–6 funds, deterministic highlights, auth-scoped CRUD; `test_comparison_api.py` |
| 10 | AI providers + explain/chat | ✅ Done | Groq/OpenAI providers configured purely by env, `MockProvider`, explain (optional auth), chat (auth), conversation persistence with ordered timestamps |
| 11 | RAG (pgvector + fallback) | ✅ Done | 10 seeded documents / 21 chunks in local DB; embeddings blocked by OpenAI `insufficient_quota`; keyword fallback implemented in `RagService.keyword_search` and used automatically when vector retrieval fails/returns nothing (verified live: 4 passages retrieved) |
| 12 | Safety guardrails + citation validation + rate limiting | ✅ Done | Input/output guardrails, refusal markers, invalid citation stripping, 429 with `Retry-After`; `test_safety.py`, `test_ai_api.py` |
| 13 | Admin API | ✅ Done | CSV import (AMFI + simple), metric refresh, ingestion run listing; `test_admin.py` |
| 14 | Frontend SPA | ✅ Done | 11 routes/pages, fund search picker, charts, compare table + CSV export, AI explainer/chat, saved comparisons, profile; 13 Vitest tests; production build succeeds |
| 15 | Evaluation harness | ✅ Done (mock verified; real run pending) | 55-case dataset, `evaluate.py`, `report.py`; mock run 43/55 with 0 errors (advisory failures expected under echo provider); real-provider run blocked on API keys |
| 16 | Docs, scripts, deploy configs, CI | ✅ Done (deploy unexecuted) | `README.md`, `docs/*`, `scripts/{setup.sh,setup.ps1,run_local.sh,health_check.py}`, Dockerfiles, `docker-compose.yml`, `render.yaml`, `frontend/vercel.json`, `.github/workflows/ci.yml` |

## Verification log

| Check | Command | Result |
|---|---|---|
| Backend tests | `cd backend && ../.venv/bin/python -m pytest` | **170 passed, 1 warning** |
| Frontend tests | `cd frontend && npm test` | **13 passed (4 files)** |
| Frontend build | `cd frontend && npm run build` | Success; chunks: react 52 KB, supabase 229 KB, index 372 KB, charts 437 KB |
| Alembic sync | scratch DBs (Alembic-only and schema.sql→stamp) + local dev + `alembic check` | All clean; vector(1536), HNSW index, 17 policies, RLS on 11 tables, indexes match ORM |
| Evaluation (mock) | `.venv/bin/python evaluation/evaluate.py --mock` | **43/55 pass, 0 errors**; non-advisory categories 100%, advisory 0% by design (mock never refuses) |
| Live health | `.venv/bin/python scripts/health_check.py --api http://127.0.0.1:8010 --web http://127.0.0.1:5180` | All critical checks passed (AI unconfigured warning expected) |
| Live data | `/api/funds/filters` via Vite proxy | 14,314 funds, 60 with history, 73,877 NAV observations, latest 2026-12-29, 73 categories, 55 AMCs |
| Local RAG seed | `POST /api/rag/documents/seed` | 10 documents, 21 chunks, 0 embedded |
| Supabase reconciliation migration | MCP `apply_migration reconcile_indexes_and_profile_types` | Applied successfully |

## Pending / blocked (with what is needed)

| Item | Blocker | To complete |
|---|---|---|
| Real-LLM evaluation baseline | Keys are configured; Groq free-tier rate limits (429) interrupt full 55-case runs, and the OpenAI key currently has no credits for embeddings | Run `.venv/bin/python evaluation/evaluate.py --category factual_metrics` (and other categories) paced across the minute; commit full `evaluation/reports/latest.json` + Markdown report; add OpenAI credits or keep keyword-fallback retrieval |
| Supabase runtime database | `backend/.env` `DATABASE_URL` points to local Postgres `:5433`; DB password for Supabase not available | Paste Supabase transaction pooler URL (URL-encoded password, `?sslmode=require`) into `backend/.env`, run `alembic upgrade head` (already applied), ingest data against it |
| Live deployment (Render + Vercel) | Render/Vercel CLI not authenticated | Follow `docs/deployment.md`: create Render blueprint service, Vercel project with `frontend/` root, set env vars/CORS/redirect URLs, deploy, run health check |
| Semantic RAG retrieval locally | `OPENAI_API_KEY` present but credit balance exhausted (`insufficient_quota`); `/api/rag/embed-pending` returns `embedding_provider_error` | Add credits at platform.openai.com billing, then `POST /api/rag/embed-pending` with admin key; until then keyword fallback retrieval works and supplies sources |
| Supabase production auth end-to-end test | Requires deployed frontend + Supabase email settings | Create a test user, verify login, saved comparisons RLS via API |

## Known limitations

- Rate limiting is in-process (single instance); use a shared store if scaling horizontally.
- Guardrails are pattern-based; evaluation and output scanning reduce but do not eliminate model risk.
- RAG retrieval uses embeddings only when `OPENAI_API_KEY` is configured; otherwise keyword matching.
- Expense ratio, exit load, holdings, fund managers and live news are not in the dataset; the AI is instructed to say so (covered by out-of-scope evaluation cases).
- Metric history covers the 60 watchlist schemes (5 years of daily NAV); the remaining ~14.2k master schemes are searchable but report insufficient history until ingested.

## Local notes

- Local PostgreSQL 18 + pgvector runs on port `5433`; dev database `fundlens`, tests use `fundlens_test` (dropped/recreated by `conftest.py` — never run pytest concurrently).
- Two FundLens smoke servers were used during verification: API on `127.0.0.1:8010`, Vite on `127.0.0.1:5180` (use `scripts/run_local.sh` for standard ports 8000/5173). Another unrelated project occupies 5173 on this machine; check ports before starting.
- Backend `.env` is untracked and omitted from git; `.env.example` files document required variables.
