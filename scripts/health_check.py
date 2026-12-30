#!/usr/bin/env python3
"""Quick post-deploy / local smoke check for FundLens using only the standard library.

Usage:
    python scripts/health_check.py --api http://127.0.0.1:8000 [--web http://127.0.0.1:5173]

Exits non-zero if any critical check fails.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request


def get_json(url: str, timeout: float = 20.0) -> tuple[int, dict | list | None]:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            body = json.loads(exc.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            body = None
        return exc.code, body
    except Exception as exc:  # noqa: BLE001
        return 0, {"_error": f"{type(exc).__name__}: {exc}"}


def main() -> int:
    parser = argparse.ArgumentParser(description="FundLens smoke check")
    parser.add_argument("--api", default="http://127.0.0.1:8000", help="API base URL")
    parser.add_argument("--web", default=None, help="Optional frontend URL to check")
    args = parser.parse_args()
    api = args.api.rstrip("/")

    failures: list[str] = []

    def report(name: str, ok: bool, detail: str, critical: bool = True) -> None:
        marker = "PASS" if ok else ("FAIL" if critical else "WARN")
        print(f"[{marker}] {name}: {detail}")
        if not ok and critical:
            failures.append(name)

    status, health = get_json(f"{api}/api/health")
    healthy = status == 200 and isinstance(health, dict) and health.get("status") == "ok"
    report("health", healthy, f"HTTP {status} {health if not healthy else ''}".strip())

    if healthy and isinstance(health, dict):
        ai = health.get("ai") or {}
        print(
            f"[INFO] ai: configured={ai.get('configured')} provider={ai.get('provider')} "
            f"model={ai.get('model')} missing={ai.get('missing_config')}"
        )

    status, filters = get_json(f"{api}/api/funds/filters")
    filters = filters if isinstance(filters, dict) else {}
    stats = filters.get("stats") or {}
    has_data = status == 200 and int(stats.get("total_funds") or 0) > 0 and int(stats.get("funds_with_history") or 0) > 0
    report(
        "funds",
        has_data,
        f"HTTP {status} total_funds={stats.get('total_funds')} funds_with_history={stats.get('funds_with_history')} "
        f"nav_observations={stats.get('nav_observations')} latest_nav_date={stats.get('latest_nav_date')}",
    )

    status, listing = get_json(f"{api}/api/funds?page=1&page_size=3")
    items = (listing or {}).get("items") if isinstance(listing, dict) else None
    report("fund list", status == 200 and isinstance(items, list) and len(items) > 0, f"HTTP {status} items={len(items or [])}")

    if items:
        fund_id = items[0].get("id")
        status, metrics = get_json(f"{api}/api/funds/{fund_id}/metrics")
        metrics = metrics if isinstance(metrics, dict) else {}
        payload = metrics.get("metrics") if isinstance(metrics.get("metrics"), dict) else {}
        report(
            "fund metrics",
            status == 200 and bool(payload),
            f"HTTP {status} scheme={items[0].get('scheme_name')} payload_keys={list(payload.keys())[:8]}",
            critical=False,
        )

    status, ai_status = get_json(f"{api}/api/ai/status")
    if status == 200 and isinstance(ai_status, dict):
        print(
            f"[INFO] rag: configured={ai_status.get('configured')} provider={ai_status.get('provider')} "
            f"model={ai_status.get('model')} documents={ai_status.get('document_count')} "
            f"embedded_chunks={ai_status.get('embedded_chunk_count')}"
        )
        if ai_status.get("document_count") in (0, None):
            print("[WARN] rag: no knowledge documents seeded (POST /api/rag/documents/seed with X-Admin-Key)")
        if not ai_status.get("configured"):
            print("[WARN] rag: AI provider not configured; AI endpoints will return 503 ai_not_configured")
    else:
        report("ai status", False, f"HTTP {status} {ai_status}", critical=False)

    status, docs = get_json(f"{api}/api/health")
    report("api docs", status == 200, f"HTTP {status}", critical=False)

    if args.web:
        try:
            with urllib.request.urlopen(args.web.rstrip("/"), timeout=20) as response:
                html = response.read().decode("utf-8", errors="replace")
            report("frontend", response.status == 200 and "FundLens" in html, f"HTTP {response.status} title_present={'FundLens' in html}")
        except Exception as exc:  # noqa: BLE001
            report("frontend", False, f"{type(exc).__name__}: {exc}")

    if failures:
        print(f"\nFAILED checks: {', '.join(failures)}")
        return 1
    print("\nAll critical checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
