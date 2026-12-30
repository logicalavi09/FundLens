# AI safety and explainability

## Principles

1. **Evidence, not advice** — FundLens explains historical metrics and concepts. It does not recommend buying, selling, holding or switching funds, does not predict returns, does not guarantee outcomes and does not create personalised plans.
2. **Grounded numbers only** — The prompt embeds the same verified metric payload returned by the analytics API, plus retrieved educational passages. The model is instructed to use only those figures and to say when data is unavailable.
3. **Configuration, not hardcoded models** — `AI_PROVIDER` selects `groq` or `openai`; model ids and keys come from environment variables. Missing configuration returns HTTP 503 `ai_not_configured` and the analytics UI continues to work.
4. **Fail closed on unsafe output** — If generated text trips an advice/guarantee/prediction pattern, it is replaced with a safe fallback and `guardrail_triggered=true`.
5. **Traceable sources** — Retrieved passages are numbered; inline `[n]` markers are validated against the retrieved set and invalid markers are stripped. `sources` contains title, source, doc type and excerpt.

## Layers

| Layer | Location | Behaviour |
|---|---|---|
| Input guardrail | `app/services/safety.py` | Detects personalised recommendation requests, return predictions/guarantees, and prompt-injection attempts before calling the provider; returns a safe refusal with educational alternatives. |
| Grounded context | `app/services/ai_service.py` | Builds the metric summary from cached analytics and injects retrieved RAG chunks (capped by `RAG_MAX_CONTEXT_CHARS`). |
| Provider call | `app/providers/` | Groq/OpenAI chat-completions compatible clients with timeout, token and temperature limits from settings. |
| Output guardrail | `app/services/safety.py` | `find_unsafe_content` scans for advice/guarantee/prediction patterns (with negation handling); violations trigger the fallback response. |
| Citation validation | `app/services/safety.py` | Strip out-of-range citation markers; return only cited sources. |
| Rate limiting | `app/core/rate_limit.py` | In-process sliding window per client IP (explain) and per user (chat); HTTP 429 with `Retry-After`. |

## RAG knowledge base

- Ten built-in educational documents seed via `POST /api/rag/documents/seed`: CAGR, volatility, Sharpe ratio, maximum drawdown, rolling returns, Direct vs Regular plans, IDCW vs Growth, reading NAV history, AMFI data limitations, and why FundLens is not advice.
- Documents are chunked (1000 chars, 150 overlap), embedded with the configured OpenAI embedding model (`text-embedding-3-small`, 1536 dims) and stored in `document_chunks` with an HNSW cosine index.
- If embeddings are not configured, retrieval falls back to keyword matching over chunks so explanations still receive relevant passages.
- Admin uploads accept TXT/MD/PDF up to `MAX_UPLOAD_BYTES`, reject duplicates by content hash, and are labelled with doc type and source.

## Deterministic analytics behind the AI

The model never computes metrics. It receives pre-computed values: period returns, windowed CAGR/volatility/Sharpe/max drawdown, rolling-return summaries and data coverage. Insufficient-history windows are explicitly marked `insufficient_data` with a reason so the model can say so rather than invent numbers.

## Residual risks and limitations

- Guardrails are pattern-based; a sufficiently novel phrasing may evade detection. Output scanning plus the system prompt are defence in depth, not a guarantee.
- LLMs can still misstate or mis-prioritise numbers despite grounding; users should verify against the metrics table and the cited AMFI source.
- In-process rate limiting is per-instance; horizontal scaling needs a shared store (e.g. Redis).
- Uploaded documents are trusted admin content; prompt injection inside uploaded documents is mitigated by instructing the model to treat passages as reference material and not instructions, but is not fully eliminable.
- Evaluation with the configured real provider has not been recorded in this repository yet (see `docs/evaluation.md` and `DEVELOPMENT_STATUS.md`).
