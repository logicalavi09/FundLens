# Database guide

PostgreSQL 17/18 with the `vector` extension (pgvector). On Supabase the extension lives in the `extensions` schema; the backend adds `options=-csearch_path=public,extensions` to libpq connections so `vector` types resolve on every pooled connection.

## Tables

| Table | Purpose | Ownership / RLS |
|---|---|---|
| `profiles` | Display name and metadata per Supabase user (`id = auth.users.id`) | Own row only (`auth.uid() = id`) |
| `mutual_funds` | AMFI scheme master (~14k schemes) with latest NAV snapshot | Public read-only |
| `nav_history` | Daily NAV observations per scheme (unique on fund + date) | Public read-only |
| `fund_metrics` | Cached metric payload per fund (JSONB) with TTL | Public read-only |
| `comparisons` | Saved comparisons (name, notes) | Owner CRUD |
| `comparison_funds` | Ordered funds per saved comparison | Owner CRUD via parent ownership |
| `chat_history` | AI chat messages (user/assistant) with sources | Owner CRUD; inserts only as `user_id = auth.uid()` |
| `knowledge_documents` | Educational source documents (title, source, type, hash) | Public read-only; writes via service/admin |
| `document_chunks` | Chunked text with `vector(1536)` embedding; HNSW cosine index | Public read-only; writes via service/admin |
| `evaluation_results` | Persisted evaluation run results | Service-role only (RLS, no public policies) |
| `ingestion_runs` | Operational log of ingestion jobs | Service-role only (RLS) |

The backend connects as the database owner/service role, which bypasses RLS; RLS protects direct Supabase client access with `anon`/`authenticated` JWTs. Grants follow least privilege: `anon`/`authenticated` only get `select` on public market/knowledge tables; authenticated users get scoped access to `profiles`, `comparisons`, `comparison_funds`, `chat_history`.

`handle_new_user()` + trigger creates a profile row automatically when a Supabase auth user is inserted.

## Migrations (Alembic)

```bash
cd backend
alembic upgrade head      # apply migrations
alembic current           # show current revision
alembic check             # verify models match migrations (CI runs this)
alembic revision --autogenerate -m "describe change"
```

`alembic/env.py` reads `DATABASE_URL` from application settings and skips tables in schemas other than `public`/`extensions` (so Supabase's `auth` schema is ignored). The initial migration `0185bd1ab459` creates the extension, all tables/indexes (including the HNSW index `idx_document_chunks_embedding_hnsw`), and applies RLS policies and grants matching `database/schema.sql`. Follow-up migration `7c2f9e1a4b6d` reconciles index definitions (DESC ordering, partial `idx_mutual_funds_has_history`, filter indexes on AMC/category/plan, `idx_comparisons_user_created`, `idx_knowledge_documents_active`) and aligns `profiles.display_name` to `varchar(80)`, making both bootstrap paths converge on the ORM models (`alembic check` is clean).

## Local bootstrap

For a plain local PostgreSQL (not Supabase), run `database/local_bootstrap.sql` first. It creates minimal `anon`/`authenticated` roles and an `auth` schema stub (`auth.users`, `auth.uid()`), then apply `database/schema.sql` (or `alembic upgrade head` on an empty database after the bootstrap). Supabase already provides these objects.

## Fresh Supabase project

1. Copy the Transaction pooler connection string into `backend/.env` as `DATABASE_URL` (URL-encode the password, keep `?sslmode=require`).
2. `cd backend && ../.venv/bin/alembic upgrade head`
3. Optionally verify in the Supabase SQL editor: `select relname, relrowsecurity from pg_class where relname in (...)`.
4. Run the data pipeline (`python -m app.data_pipeline.import_nav --mode all`) pointed at Supabase, or import a CSV through `/api/admin/import-csv`.

## Data pipeline tables

- `mutual_funds` is upserted by `scheme_code` (AMFI code).
- `nav_history` is upserted by `(fund_id, nav_date)`; cleaned data removes non-positive NAVs, duplicate dates and malformed rows.
- `ingestion_runs` records source, mode, counts, status and `finished_at`.
- `fund_metrics` stores the full computed payload plus `computed_at`; the metrics service refreshes entries when the latest NAV date changes or the TTL (24h) expires.
