# Architecture

## Overview

FundLens separates concerns into four layers:

1. **React SPA** (`frontend/`) — presentation and client-side interaction only. All numbers come from the API; the UI never computes analytics from raw NAV data.
2. **FastAPI application** (`backend/app/`) — validation, auth, analytics, comparison, AI orchestration, RAG retrieval, admin operations.
3. **PostgreSQL + pgvector** — system of record for funds, NAV history, cached metrics, user data and knowledge documents. Row-level security (RLS) is the last line of defence for user-owned rows when accessed with Supabase's `anon`/`authenticated` roles.
4. **External providers** — AMFI NAV feeds (ingestion) and Groq/OpenAI (LLM + embeddings), both configured entirely through environment variables.

```
backend/app/
  main.py              # app factory, middleware, exception handlers, lifespan
  config.py            # pydantic-settings Settings (12-factor)
  core/
    database.py        # engine/session, search_path handling (public + extensions)
    security.py        # JWT verification (JWKS + HS256 fallback), admin key check
    rate_limit.py      # in-process sliding-window limiter for AI endpoints
    exceptions.py      # AppError hierarchy → {"error": {...}} JSON
    logging.py         # request-scoped structured logging
  api/                 # routers; thin controllers delegating to services
  services/
    analytics.py       # pure pandas/numpy metric calculations
    metrics_service.py # cache read/refresh of fund_metrics
    nav_service.py     # NAV series access / normalisation
    comparison_service.py # side-by-side payload + highlight construction
    ai_service.py      # prompt building, explain/chat orchestration, persistence
    rag_service.py     # document chunking, retrieval, seeding, embedding
    embedding_service.py
    safety.py          # input/output guardrails, citation validation, fallback text
  providers/           # BaseAIProvider, Groq/OpenAI implementations, MockProvider, registry
  repositories/        # SQLAlchemy data access (funds, NAV)
  data_pipeline/       # AMFI fetch/clean/validate/import, watchlist, knowledge seed
  models/              # declarative models (fund, user, comparison, RAG, evaluation)
  schemas/             # Pydantic contracts
```

## Key request flows

### Fund analytics
1. `GET /api/funds` lists schemes from the AMFI master with optional search/filter/sort/pagination.
2. `GET /api/funds/{id}/nav` returns a (down-sampled) NAV series.
3. `GET /api/funds/{id}/metrics` returns cached metrics from `fund_metrics`; recomputes when stale or `?refresh=true`.
4. `POST /api/compare` validates 2–6 distinct fund ids, loads/computes each fund's metrics, builds deterministic `highlights`, and returns everything the comparison table/UI needs.

Metric conventions:
- CAGR: `(end/start)^(365/days) - 1`.
- Volatility: annualised standard deviation of daily returns (`sqrt(252)`).
- Sharpe: annualised excess return over configurable risk-free rate divided by volatility.
- Maximum drawdown: worst peak-to-trough decline in the window.
- Rolling returns: overlapping windows stepped daily; distributions summarised (min/max/mean/median/percentiles, `% positive`) with a capped series for charting.
- Insufficient history returns `status="insufficient_data"` with a `reason`; values are never extrapolated.

### AI explain / chat
1. `POST /api/ai/explain` (optional auth) or `POST /api/ai/chat` (auth required).
2. Rate limiting runs before provider calls (per-IP for explain, per-user for chat).
3. Input guardrail screens for personalised advice requests, predictions, guarantees and prompt injection.
4. Verified fund metric payloads are assembled from cached analytics; RAG retrieves top-k educational passages via pgvector cosine similarity (keyword fallback if embeddings are not configured).
5. The provider (`GroqProvider` / `OpenAIProvider`) is chosen from `AI_PROVIDER`; API keys and model names must come from env. Missing configuration → HTTP 503 `ai_not_configured`.
6. Output guardrail scans the model answer; unsafe content is replaced with a safe fallback (`guardrail_triggered=true`).
7. Citation markers are validated against retrieved sources; invalid markers are stripped before returning `answer` + `sources`.
8. Chat exchanges persist ordered user/assistant rows in `chat_history` (explicit timestamps avoid same-transaction ties) and support listing, fetching and deleting conversations.

### Ingestion
`python -m app.data_pipeline.import_nav` supports `--mode master|history|all|csv`, optional AMC filtering, lookback/date bounds, incremental refresh and per-run limits. Runs create an `ingestion_runs` row with counts and status, then `MetricsService.refresh_all` recomputes cached metrics for funds with history.

## Design decisions

- **No hardcoded model names or keys**: provider/model are configuration; tests use `MockProvider`.
- **Verified data only**: prompts include the same metric payload the API returns, not free-form model memory.
- **Hydration-safe dev DB**: `extensions` schema (pgvector on Supabase) is placed on the search path via libpq `options` so pooled connections do not depend on session state.
- **Stateless API**: suitable for Render/Render-like platforms; rate limiting is in-process (single instance) and should move to a shared store if scaled horizontally.
- **Migrations**: Alembic owns schema evolution; `alembic check` runs in CI to detect model/schema drift.
