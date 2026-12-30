# Deployment guide

Target topology: **Supabase** (PostgreSQL + pgvector + Auth) → **Render** (FastAPI Docker web service) → **Vercel** (React SPA). Any equivalent platform works; Docker Compose runs the whole stack locally.

> Status in this repository: all configuration files exist and the local stack is verified. The live Render/Vercel deployment has **not** been executed because the Vercel CLI is not authenticated here; follow the steps below after signing in. Supabase project `rslxvygtejokhwnnonlv` already has the initial schema applied.

## 1. Supabase

1. Create/confirm the project (PostgreSQL 15+ with `vector` extension available).
2. Apply schema either from CI/local:
   ```bash
   cd backend
   DATABASE_URL='postgresql+psycopg://postgres.<ref>:<url-encoded-password>@aws-0-<region>.pooler.supabase.com:6543/postgres?sslmode=require' \
     ../.venv/bin/alembic upgrade head
   ```
   (This project's schema is already applied; verify with `alembic current`.)
3. Authentication → URL Configuration: set Site URL and add redirect URLs for `http://localhost:5173` and `https://<vercel-domain>`.
4. Authentication → Providers → Email: enable email/password (disable "Confirm email" for quick testing or configure SMTP for real signups).
5. Project Settings → API: copy the project URL and publishable key for the frontend. Never expose the service_role key or database password to the frontend.
6. Load data against Supabase (from your machine, using the pooler URL in `backend/.env` temporarily):
   ```bash
   cd backend
   ../.venv/bin/python -m app.data_pipeline.import_nav --mode all
   curl -X POST https://<render-api-domain>/api/rag/documents/seed -H "X-Admin-Key: <ADMIN_API_KEY>"
   ```
   For embeddings, set `OPENAI_API_KEY` on the service and call `POST /api/rag/embed-pending` with the admin key.
7. Verify RLS is enabled on all tables and only intended policies exist (Supabase Advisors → Security; or query `pg_policies`).

## 2. Backend on Render

`render.yaml` defines the `fundlens-api` Docker web service (`rootDir: backend`, health check `/api/health`).

1. Push the repository to GitHub and connect it in Render (New → Blueprint), or create a Web Service manually with Runtime **Docker**, root directory `backend`, Dockerfile `./Dockerfile`.
2. Set environment variables in the Render dashboard (values marked `sync: false`):
   - `DATABASE_URL` — Supabase transaction pooler URL with `?sslmode=require`
   - `SUPABASE_URL` — `https://<ref>.supabase.co` (enables JWKS verification for asymmetric JWTs)
   - `SUPABASE_JWT_SECRET` — only if the Supabase project still uses legacy HS256 tokens
   - `ADMIN_API_KEY` — long random string (e.g. `openssl rand -hex 32`)
   - `CORS_ORIGINS` — `https://<your-vercel-domain>` (comma-separated; add preview domains if needed)
   - `GROQ_API_KEY`, `GROQ_MODEL` (or `OPENAI_API_KEY`, `OPENAI_MODEL`, plus `AI_PROVIDER=openai`)
   - optional: `OPENAI_API_KEY` for embeddings, `AI_RATE_LIMIT_PER_MINUTE`
3. Deploy. Render's health check must pass at `/api/health`.
4. First deploy migrations: either run `alembic upgrade head` from your machine against the Supabase URL (recommended before deploying code), or use Render Shell on the service (`alembic upgrade head`).
5. Verify:
   ```bash
   .venv/bin/python scripts/health_check.py --api https://<render-api-domain>
   ```
   Expected: health 200, `total_funds > 0`, `funds_with_history > 0`, AI configured true if keys are set.

Notes:
- The Docker image runs as a non-root user and honours `$PORT` (Render sets it).
- Free instances sleep when idle; first request may take ~30–60 s.
- Rate limiting is in-process; keep one instance or add a shared store for horizontal scaling.
- Ingestion is CPU/network heavy; run it locally or as a one-off job rather than inside the web service.

## 3. Frontend on Vercel

1. Vercel → Add New Project → import the repo, set Root Directory to `frontend`.
2. Framework preset **Vite**; `frontend/vercel.json` sets build command, output directory `dist`, and SPA rewrites.
3. Environment variables (Production and Preview):
   - `VITE_API_BASE_URL` = `https://<render-api-domain>` (e.g. `https://fundlens-api.onrender.com`)
   - `VITE_SUPABASE_URL` = `https://<ref>.supabase.co`
   - `VITE_SUPABASE_ANON_KEY` = publishable/anon key
   - Do **not** set `VITE_DEV_ACCESS_TOKEN` in production.
4. Deploy, then add the resulting domain(s) to `CORS_ORIGINS` on Render and to Supabase Auth redirect URLs.
5. Verify the app: Landing → Explore → Fund Detail (charts/metrics) → Compare → Ask AI (with keys configured) → Register/Login → Save comparison → Profile.

CLI alternative:
```bash
npm i -g vercel
cd frontend && vercel login && vercel --prod
```

## 4. Docker Compose (self-hosted / local production-like)

```bash
cp backend/.env.example .env   # set ADMIN_API_KEY and optional AI keys for compose interpolation
docker compose up --build
```

- Web UI: http://localhost:8080 (nginx proxies `/api` to the `api` service)
- API docs: http://localhost:8000/docs
- Database: PostgreSQL + pgvector on host port `5433` with the schema auto-applied on first start.
- Populate data after startup:
  ```bash
  docker compose exec api python -m app.data_pipeline.import_nav --mode all
  curl -X POST http://localhost:8000/api/rag/documents/seed -H "X-Admin-Key: <ADMIN_API_KEY>"
  ```

## 5. Continuous integration

`.github/workflows/ci.yml` runs on pushes/PRs:
- Backend job: Python 3.13, pgvector service container, creates `fundlens_test` and `fundlens_alembic`, checks `alembic upgrade head` + `alembic check`, runs `pytest`, and runs the mock evaluation smoke (`--limit 5`).
- Frontend job: Node 24, `npm ci`, `npm test`, `npm run build`.

## 6. Post-deploy checklist

- [ ] `/api/health` returns `status: ok`, `database: ok`
- [ ] `/api/funds/filters` shows expected counts and latest NAV date
- [ ] `/docs` (if enabled) loads; consider disabling in production if not needed (`ENABLE_DOCS=false`)
- [ ] RAG documents seeded (`/api/ai/status` shows `document_count > 0`); embeddings configured if semantic retrieval is desired
- [ ] AI keys set (`configured: true`); test `/api/ai/explain` and a chat message
- [ ] Supabase signup/login works from the Vercel origin; CORS allows it
- [ ] Saved comparison create/rename/delete works and is owner-scoped
- [ ] `scripts/health_check.py --api ... --web ...` passes
- [ ] Evaluation run recorded with the real provider (`evaluation/evaluate.py`) and report committed

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `type "vector" does not exist` | `search_path` missing `extensions`; ensure `DATABASE_URL` uses `postgresql+psycopg://` so the app adds `-csearch_path=public,extensions`, and the extension exists in `extensions`. |
| `401 unauthorized` after login | `SUPABASE_URL` missing/wrong on the backend (JWKS), or legacy HS256 project without `SUPABASE_JWT_SECRET`. |
| Browser CORS error | Frontend origin missing from `CORS_ORIGINS` on the backend. |
| AI endpoints return 503 `ai_not_configured` | `GROQ_API_KEY`/`GROQ_MODEL` or `OPENAI_API_KEY`/`OPENAI_MODEL` missing for the selected `AI_PROVIDER`. |
| Answers lack `[n]` citations / retrieval weak | Embeddings not configured (`OPENAI_API_KEY` + `POST /api/rag/embed-pending`); documents not seeded. |
| Render timeout on first request | Free instance woke from sleep; retry. |
| Saved comparisons empty after deploy | Expected: saves are per authenticated Supabase user. |
