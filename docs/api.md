# API reference

Base URL: `/api`. Interactive OpenAPI docs are served at `/docs` when `ENABLE_DOCS=true`.

Errors use a consistent envelope:

```json
{ "error": { "code": "validation_error", "message": "human readable", "details": {} } }
```

Common codes: `validation_error` (422), `not_found` (404), `unauthorized` (401), `forbidden` (403), `conflict` (409), `rate_limited` (429 with `Retry-After`), `ai_not_configured` (503), `unsupported_file` (415), `internal_error` (500).

Auth headers:
- `Authorization: Bearer <Supabase access token>` for user-owned resources.
- `X-Admin-Key: <ADMIN_API_KEY>` for admin and RAG document management endpoints.

## Health

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/health` | none | `{status, service, version, environment, database, ai: {configured, provider, model, missing_config}}` |

## Funds (public read)

| Method | Path | Description |
|---|---|---|
| GET | `/funds` | List funds. Query: `search`, `category`, `amc`, `plan=Direct|Regular`, `has_history`, `sort=name|name_desc|nav_points|latest_nav_date`, `page`, `page_size` (≤100). `search` matches name/AMC and exact scheme code for numeric input. |
| GET | `/funds/filters` | Filter facets (`categories`, `amcs`, `plans`) and `stats` (`total_funds`, `funds_with_history`, `nav_observations`, `latest_nav_date`). |
| GET | `/funds/{fund_id}` | Fund profile. |
| GET | `/funds/{fund_id}/nav` | NAV series. Query: `start_date`, `end_date`, `max_points` (10–10000). |
| GET | `/funds/{fund_id}/metrics` | Cached/computed metrics payload. Query: `refresh=true` to force recomputation. |

Metrics payload fields include `schema_version`, `status`, `reason`, `as_of_date`, `history_start_date`, `history_end_date`, `data_points`, `period_returns` (`1M/3M/6M/1Y/3Y/5Y`), `windows` (`1Y/3Y/5Y/since_inception` with `cagr`, `volatility`, `sharpe`, `max_drawdown`), and `rolling` (`1Y`, `3Y` distributions).

## Comparison

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/compare` | none | Body `{ "fund_ids": [uuid, ...] }` (2–6 distinct). Returns `funds[]` each with `fund`, `summary`, `metrics`, `cached`; deterministic `highlights[]`; `generated_at`, `source`, `disclaimer`. |
| POST | `/comparisons` | required | Save `{name, fund_ids, notes?}` (2–6 funds). |
| GET | `/comparisons` | required | List current user's saved comparisons. |
| GET | `/comparisons/{id}` | required | Saved comparison detail. |
| PATCH | `/comparisons/{id}` | required | Rename / update notes. |
| DELETE | `/comparisons/{id}` | required | Delete. |

## AI

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/ai/status` | none | `{provider, model, configured, message, embeddings_configured, embedding_model, document_count, disclaimer}` |
| POST | `/ai/explain` | optional | Body `{fund_ids: [1–4 uuids], question?}`. Rate-limited. Returns `answer`, `provider`, `model`, `funds`, `sources`, `guardrail_triggered`, `latency_ms`. |
| POST | `/ai/chat` | required | Body `{message, conversation_id?, fund_ids?}` (1–4 fund ids). Persists conversation and returns the assistant reply with sources. |
| GET | `/ai/chat/conversations` | required | List the user's conversations. |
| GET | `/ai/chat/conversations/{id}` | required | Conversation with ordered messages. |
| DELETE | `/ai/chat/conversations/{id}` | required | Delete conversation. |

## RAG

| Method | Path | Auth | Description |
|---|---|---|---|
| POST | `/rag/search` | none | Body `{query, top_k?}`. Vector or keyword retrieval over educational chunks. |
| GET | `/rag/documents` | admin | List documents (`page`, `page_size`). |
| POST | `/rag/documents` | admin | Upload `multipart/form-data` with `file` (TXT/MD/PDF) plus optional `title`, `source`, `doc_type`, `publication_date`. Size limited by `MAX_UPLOAD_BYTES`. |
| DELETE | `/rag/documents/{id}` | admin | Delete document and its chunks. |
| POST | `/rag/documents/seed` | admin | Idempotently seed 10 built-in educational documents. |
| POST | `/rag/embed-pending` | admin | Embed chunks missing vectors using the configured OpenAI embedding model. |

## Admin

All require `X-Admin-Key`.

| Method | Path | Description |
|---|---|---|
| POST | `/admin/import-csv` | Upload AMFI or simple NAV CSV and upsert funds/NAV. |
| POST | `/admin/refresh-metrics` | Recompute cached metrics; returns `{funds_checked, computed, insufficient}`. |
| GET | `/admin/ingestion-runs` | Paginated ingestion run history. |

## Auth / profile

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/auth/me` | required | Profile (creates default profile if absent). |
| PATCH | `/auth/me` | required | Update `display_name`. |
| DELETE | `/auth/me` | required | Delete the user's profile, saved comparisons and chat history. |

## Example: compare two funds

```bash
curl -s http://127.0.0.1:8000/api/funds?search=119528 | jq '.items[0] | {id, scheme_name}'
curl -s -X POST http://127.0.0.1:8000/api/compare \
  -H 'Content-Type: application/json' \
  -d '{"fund_ids":["<id-1>","<id-2>"]}' | jq '{highlights, funds: [.funds[].fund.scheme_name]}'
```

## Example: explain (with provider configured)

```bash
curl -s -X POST http://127.0.0.1:8000/api/ai/explain \
  -H 'Content-Type: application/json' \
  -d '{"fund_ids":["<id>"],"question":"How is volatility measured for this fund?"}' | jq
```
