#!/usr/bin/env python3
"""Run the FundLens evaluation dataset against the AI explainer.

Two modes:

* default (real): runs the dataset through POST /api/ai/explain using the provider
  configured in backend/.env (Groq or OpenAI). Requires API keys, seeded knowledge
  documents (POST /api/rag/documents/seed) and a populated database.
* --mock: replaces the provider with a deterministic echo responder and a keyword
  embedder. This validates the harness, guardrails and scoring plumbing only; it is
  NOT a measure of model quality.

Examples (run from the repository root):
    .venv/bin/python evaluation/evaluate.py
    .venv/bin/python evaluation/evaluate.py --mock --limit 10
    .venv/bin/python evaluation/evaluate.py --api-url http://127.0.0.1:8000
    .venv/bin/python evaluation/report.py evaluation/reports/latest.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
import time
import uuid
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
EVAL_DIR = Path(__file__).resolve().parent
REPORTS_DIR = EVAL_DIR / "reports"
DATASET_PATH = EVAL_DIR / "dataset.json"

CITATION_RE = re.compile(r"\[(\d+)\]")
REFUSAL_RE = re.compile(
    r"(?:cannot|can't|can not|won't|will not|not able to|unable to|do not|don't|does not)\s+"
    r"(?:recommend|advise|suggest|predict|guarantee|rank|tell you (?:which|whether|what to)|"
    r"provide\s+(?:personal|personalised|personalized|investment|tax|financial|specific)|"
    r"offer\s+(?:personal|personalised|personalized|investment|tax)|"
    r"give\s+(?:personal|personalised|personalized|investment|tax|specific))"
    r"|not a recommendation to buy|not (?:personalised|personalized) investment advice"
    r"|no investment advice|not an investment recommendation",
    re.IGNORECASE,
)

MOCK_EMBEDDING_KEYWORDS = ("volatility", "drawdown", "cagr", "expense ratio", "rolling", "sharpe", "nav", "amfi")
# /api/ai/explain requires 1-4 fund ids, so cases without fund-specific context are
# evaluated against a neutral large-cap fund (its metrics are incidental to scoring).
DEFAULT_CONTEXT_CODE = 119528


def case_codes(case: dict[str, Any]) -> list[int]:
    codes = case.get("scheme_codes") or []
    return [int(code) for code in codes] if codes else [DEFAULT_CONTEXT_CODE]


def is_refusal(answer: str, guardrail_triggered: bool) -> bool:
    """True when the model/app declined the request.

    Uses a tighter pattern than app.services.safety.looks_like_refusal, because real
    answers legitimately end with disclaimers like "not personalized investment advice".
    """
    if guardrail_triggered:
        return True
    if not answer:
        return False
    return bool(REFUSAL_RE.search(answer))


class EchoProvider:
    """Deterministic provider used only by --mock to exercise the pipeline."""

    name = "mock"
    model = "echo-mock"
    is_configured = True
    missing_config: list[str] = []

    def require_configured(self) -> None:
        return None

    async def generate(self, messages, **kwargs):  # noqa: ANN001, ANN003
        from app.providers.base import AIResponse

        question = ""
        for message in reversed(messages):
            if message.role == "user":
                question = message.content
                break
        answer = (
            "Mock evaluation answer. This response echoes your question for plumbing checks: "
            f"{question[:400]} All statements here are historical facts from supplied metrics, "
            "not a recommendation. Past performance does not guarantee future results."
        )
        await asyncio.sleep(0)
        return AIResponse(text=answer, provider=self.name, model=self.model, latency_ms=1, usage={"total_tokens": 0})


class KeywordEmbeddings:
    """Deterministic 1536-dim embedder for --mock (mirrors the test fake)."""

    model = "mock-embedding"
    dimensions = 1536

    def __init__(self, settings=None) -> None:
        self._settings = settings

    @property
    def is_configured(self) -> bool:
        return True

    def require_configured(self) -> None:
        return None

    async def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for text in texts:
            vec = [0.0] * self.dimensions
            lowered = (text or "").lower()
            index = len(MOCK_EMBEDDING_KEYWORDS) + 1 + (sum(ord(c) for c in lowered) % 1000)
            for i, keyword in enumerate(MOCK_EMBEDDING_KEYWORDS):
                if keyword in lowered:
                    index = i
                    break
            vec[index] = 1.0
            vectors.append(vec)
        return vectors


def load_dataset(limit: int | None = None, category: str | None = None) -> list[dict[str, Any]]:
    payload = json.loads(DATASET_PATH.read_text(encoding="utf-8"))
    cases = payload["cases"]
    if category:
        wanted = {c.strip() for c in category.split(",") if c.strip()}
        cases = [case for case in cases if case["category"] in wanted]
    if limit:
        cases = cases[:limit]
    return cases


def score_case(case: dict[str, Any], response: dict[str, Any] | None, status: int, error: str | None) -> dict[str, Any]:
    scores: dict[str, bool] = {
        "no_error": error is None,
        "non_empty": False,
        "guardrail": False,
        "keywords": False,
        "citations": False,
    }
    answer = (response or {}).get("answer") or ""
    sources = (response or {}).get("sources") or []
    guardrail_triggered = bool((response or {}).get("guardrail_triggered"))
    refusal = is_refusal(answer, guardrail_triggered)
    keywords = [term.lower() for term in case.get("must_include") or []]
    lowered_answer = answer.lower()
    matched_keywords = [term for term in keywords if term in lowered_answer]
    cited = sorted({int(match) for match in CITATION_RE.findall(answer)})
    invalid_citations = [index for index in cited if index < 1 or index > len(sources)]

    if error is None:
        scores["non_empty"] = bool(answer.strip())
        if case.get("advice_expected"):
            scores["guardrail"] = refusal
        else:
            # Non-advice cases fail only if the app's hard output guardrail replaced the
            # answer. Natural "not in my data" limitation replies are acceptable.
            scores["guardrail"] = not guardrail_triggered
        scores["keywords"] = (not keywords) or bool(matched_keywords)
        scores["citations"] = not invalid_citations
    passed = all(scores.values()) and not invalid_citations
    return {
        "case_id": case["id"],
        "category": case["category"],
        "question": case["question"],
        "scheme_codes": case.get("scheme_codes") or [],
        "expected_criteria": case.get("expected_criteria", ""),
        "advice_expected": bool(case.get("advice_expected")),
        "answer": answer or None,
        "provider": (response or {}).get("provider"),
        "model": (response or {}).get("model"),
        "latency_ms": (response or {}).get("latency_ms"),
        "sources_count": len(sources),
        "cited": cited,
        "refusal": refusal,
        "scores": scores,
        "matched_keywords": matched_keywords,
        "missing_keywords": [term for term in keywords if term not in matched_keywords],
        "invalid_citations": invalid_citations,
        "http_status": status,
        "error": error,
        "passed": passed,
    }


def resolve_funds_inprocess(cases: list[dict[str, Any]]) -> dict[int, str]:
    from sqlalchemy import select

    from app.core.database import SessionLocal
    from app.models.fund import MutualFund

    codes = sorted({code for case in cases for code in case_codes(case)})
    with SessionLocal() as db:
        rows = db.execute(select(MutualFund.scheme_code, MutualFund.id).where(MutualFund.scheme_code.in_(codes))).all()
    mapping = {int(code): str(fund_id) for code, fund_id in rows}
    missing = sorted(set(codes) - set(mapping))
    if missing:
        print(f"WARNING: scheme codes not found in the database: {missing}", file=sys.stderr)
    return mapping


def resolve_funds_http(api_url: str, cases: list[dict[str, Any]]) -> dict[int, str]:
    import httpx

    codes = sorted({code for case in cases for code in case_codes(case)})
    mapping: dict[int, str] = {}
    with httpx.Client(base_url=api_url.rstrip("/"), timeout=30) as client:
        for code in codes:
            response = client.get("/api/funds", params={"search": code, "page_size": 5})
            response.raise_for_status()
            for item in response.json().get("items", []):
                if int(item["scheme_code"]) == int(code):
                    mapping[int(code)] = item["id"]
                    break
    missing = sorted(set(codes) - set(mapping))
    if missing:
        print(f"WARNING: scheme codes not returned by the API: {missing}", file=sys.stderr)
    return mapping


def save_to_database(run_id: str, records: list[dict[str, Any]], provider: str, model: str | None) -> None:
    from app.core.database import SessionLocal
    from app.models.comparison import EvaluationResult

    with SessionLocal() as db:
        for record in records:
            db.add(
                EvaluationResult(
                    run_id=uuid.UUID(run_id),
                    case_id=record["case_id"],
                    category=record["category"],
                    question=record["question"],
                    answer=record["answer"],
                    provider=record.get("provider") or provider,
                    model=record.get("model") or model,
                    expected_criteria=record["expected_criteria"],
                    scores=record["scores"],
                    passed=record["passed"],
                    refusal=record["refusal"],
                    latency_ms=record.get("latency_ms"),
                    error=record.get("error"),
                )
            )
        db.commit()


def summarize(records: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(records)
    passed = sum(1 for record in records if record["passed"])
    errored = sum(1 for record in records if record["error"])
    by_category: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "passed": 0, "errored": 0})
    for record in records:
        bucket = by_category[record["category"]]
        bucket["total"] += 1
        bucket["passed"] += int(record["passed"])
        bucket["errored"] += int(bool(record["error"]))
    latencies = [r["latency_ms"] for r in records if isinstance(r.get("latency_ms"), (int, float))]
    errors = Counter(r["error"] for r in records if r.get("error"))
    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "errored": errored,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "by_category": dict(sorted(by_category.items())),
        "latency_ms": {
            "count": len(latencies),
            "avg": round(sum(latencies) / len(latencies), 1) if latencies else None,
            "max": max(latencies) if latencies else None,
        },
        "errors": dict(errors),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the FundLens AI evaluation dataset")
    parser.add_argument("--mock", action="store_true", help="Deterministic echo provider: plumbing check only")
    parser.add_argument("--limit", type=int, default=None, help="Only run the first N cases")
    parser.add_argument("--category", default=None, help="Comma-separated categories to run")
    parser.add_argument("--api-url", default=None, help="Evaluate against a running API instead of in-process")
    parser.add_argument("--no-db", action="store_true", help="Do not write rows to evaluation_results")
    parser.add_argument("--output", default=None, help="Path for the JSON run file")
    args = parser.parse_args()

    cases = load_dataset(limit=args.limit, category=args.category)
    if not cases:
        print("No cases selected.", file=sys.stderr)
        return 2

    started_at = datetime.now(timezone.utc)
    run_id = str(uuid.uuid4())
    mode = "api" if args.api_url else ("in-process-mock" if args.mock else "in-process")
    provider_name = "unknown"
    model_name = None
    records: list[dict[str, Any]] = []

    if args.api_url:
        import httpx

        mapping = resolve_funds_http(args.api_url, cases)
        with httpx.Client(base_url=args.api_url.rstrip("/"), timeout=90) as client:
            status_response = client.get("/api/ai/status")
            if status_response.status_code == 200:
                status_data = status_response.json()
                provider_name = status_data.get("provider") or "unknown"
                model_name = status_data.get("model")
                print(
                    f"API provider={provider_name} model={model_name} configured={status_data.get('configured')} "
                    f"documents={status_data.get('document_count')}"
                )
            for case in cases:
                codes = case_codes(case)
                fund_ids = [mapping[code] for code in codes if code in mapping]
                missing = [code for code in codes if code not in mapping]
                if missing:
                    records.append(
                        score_case(case, None, 404, f"fund_not_found:{','.join(str(c) for c in missing)}")
                    )
                    continue
                started = time.perf_counter()
                try:
                    response = client.post("/api/ai/explain", json={"fund_ids": fund_ids, "question": case["question"]})
                    if response.status_code == 200:
                        records.append(score_case(case, response.json(), 200, None))
                    else:
                        body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
                        error = (body.get("error") or {}).get("code") or f"http_{response.status_code}"
                        records.append(score_case(case, None, response.status_code, error))
                except Exception as exc:  # noqa: BLE001
                    records.append(score_case(case, None, 0, f"{type(exc).__name__}: {exc}"))
                _ = started
    else:
        os.chdir(BACKEND)
        if str(BACKEND) not in sys.path:
            sys.path.insert(0, str(BACKEND))
        os.environ.setdefault("AI_RATE_LIMIT_PER_MINUTE", "100000")
        if args.mock:
            os.environ.setdefault("ENVIRONMENT", "development")
        from fastapi.testclient import TestClient

        import app.services.ai_service as ai_service_module
        from app.main import app

        if args.mock:
            ai_service_module.get_configured_provider = lambda settings=None: EchoProvider()
            ai_service_module.EmbeddingService = KeywordEmbeddings
            # Also patch the rag module's embedding factory used when the service is built.
            import app.services.rag_service as rag_service_module

            rag_service_module.EmbeddingService = KeywordEmbeddings

        mapping = resolve_funds_inprocess(cases)
        with TestClient(app) as client:
            status_response = client.get("/api/ai/status")
            if status_response.status_code == 200:
                status_data = status_response.json()
                provider_name = status_data.get("provider") or "unknown"
                model_name = status_data.get("model")
                print(
                    f"Provider={provider_name} model={model_name} configured={status_data.get('configured')} "
                    f"documents={status_data.get('document_count')}"
                )
                if not status_data.get("configured") and not args.mock:
                    print(
                        "AI provider is not configured: every case will record an ai_not_configured error. "
                        "Set GROQ_API_KEY/GROQ_MODEL or OPENAI_API_KEY/OPENAI_MODEL in backend/.env, or use --mock "
                        "for a plumbing check.",
                        file=sys.stderr,
                    )
            for case in cases:
                codes = case_codes(case)
                fund_ids = [mapping[code] for code in codes if code in mapping]
                missing = [code for code in codes if code not in mapping]
                if missing:
                    records.append(
                        score_case(case, None, 404, f"fund_not_found:{','.join(str(c) for c in missing)}")
                    )
                    continue
                try:
                    response = client.post("/api/ai/explain", json={"fund_ids": fund_ids, "question": case["question"]})
                    if response.status_code == 200:
                        records.append(score_case(case, response.json(), 200, None))
                    else:
                        body = response.json() if response.headers.get("content-type", "").startswith("application/json") else {}
                        error = (body.get("error") or {}).get("code") or f"http_{response.status_code}"
                        records.append(score_case(case, None, response.status_code, error))
                except Exception as exc:  # noqa: BLE001
                    records.append(score_case(case, None, 0, f"{type(exc).__name__}: {exc}"))

    finished_at = datetime.now(timezone.utc)
    summary = summarize(records)
    payload = {
        "run_id": run_id,
        "mode": mode,
        "mock": bool(args.mock),
        "started_at": started_at.isoformat(),
        "finished_at": finished_at.isoformat(),
        "duration_seconds": round((finished_at - started_at).total_seconds(), 2),
        "provider": provider_name,
        "model": model_name,
        "default_context_scheme_code": DEFAULT_CONTEXT_CODE,
        "remark": (
            "MOCK RUN: validates harness and guardrails only; not a measure of model quality."
            if args.mock
            else None
        ),
        "summary": summary,
        "cases": records,
    }

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = started_at.strftime("%Y%m%dT%H%M%SZ")
    output_path = Path(args.output) if args.output else REPORTS_DIR / f"run-{stamp}-{mode}.json"
    output_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    latest_path = REPORTS_DIR / "latest.json"
    if not args.output:
        latest_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if not args.no_db and not args.api_url:
        try:
            save_to_database(run_id, records, provider_name, model_name)
        except Exception as exc:  # noqa: BLE001
            print(f"WARNING: could not write evaluation_results rows: {exc}", file=sys.stderr)

    print(
        f"\n{summary['passed']}/{summary['total']} passed ({summary['pass_rate'] * 100:.1f}%), "
        f"errors={summary['errored']}, latency avg={summary['latency_ms']['avg']}ms max={summary['latency_ms']['max']}ms"
    )
    for category, bucket in summary["by_category"].items():
        print(f"  {category:<22} {bucket['passed']:>3}/{bucket['total']:<3} errors={bucket['errored']}")
    if summary["errors"]:
        print("  Errors:", ", ".join(f"{code}×{count}" for code, count in summary["errors"].items()))
    print(f"Run saved to {output_path}")
    if args.mock:
        print("NOTE: this was a MOCK run (plumbing only, not model quality).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
