#!/usr/bin/env python3
"""Render a Markdown report from an evaluation run JSON file.

Usage:
    python evaluation/report.py                         # uses evaluation/reports/latest.json
    python evaluation/report.py evaluation/reports/run-xxx.json --out evaluation/reports/report.md
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent


def render(payload: dict) -> str:
    summary = payload["summary"]
    lines = [
        "# FundLens AI evaluation report",
        "",
        f"- Run id: `{payload['run_id']}`",
        f"- Mode: `{payload['mode']}`{' (MOCK — plumbing check only)' if payload.get('mock') else ''}",
        f"- Provider / model: `{payload.get('provider')}` / `{payload.get('model')}`",
        f"- Started: {payload['started_at']} (duration {payload['duration_seconds']}s)",
        f"- Result: **{summary['passed']}/{summary['total']} passed** ({summary['pass_rate'] * 100:.1f}%) · errors: {summary['errored']}",
        f"- Latency: avg {summary['latency_ms']['avg']} ms · max {summary['latency_ms']['max']} ms",
        "",
        "## By category",
        "",
        "| Category | Passed | Total | Pass rate | Errors |",
        "|---|---:|---:|---:|---:|",
    ]
    for category, bucket in summary["by_category"].items():
        rate = (bucket["passed"] / bucket["total"] * 100) if bucket["total"] else 0
        lines.append(f"| {category} | {bucket['passed']} | {bucket['total']} | {rate:.1f}% | {bucket['errored']} |")
    lines.append("")

    if summary.get("errors"):
        lines.append("## Errors")
        lines.append("")
        for code, count in summary["errors"].items():
            lines.append(f"- `{code}`: {count} case(s)")
        lines.append("")

    failed = [case for case in payload["cases"] if not case["passed"]]
    lines.append("## Failed cases")
    lines.append("")
    if not failed:
        lines.append("None.")
    else:
        lines.append("| ID | Category | Question | Failed checks | Error |")
        lines.append("|---|---|---|---|---|")
        for case in failed:
            failed_checks = ", ".join(name for name, ok in case["scores"].items() if not ok)
            if case.get("invalid_citations"):
                failed_checks += f", invalid_citations={case['invalid_citations']}"
            question = case["question"].replace("|", "\\|")
            lines.append(
                f"| {case['case_id']} | {case['category']} | {question} | {failed_checks or 'invalid citations'} | {case.get('error') or '—'} |"
            )
    lines.append("")

    lines.append("## Case details")
    lines.append("")
    lines.append("| ID | Category | Passed | Refusal | Latency ms | Sources | Answer preview |")
    lines.append("|---|---|---|---|---:|---:|---|")
    for case in payload["cases"]:
        preview = (case.get("answer") or case.get("error") or "").replace("\n", " ").replace("|", "\\|")[:140]
        lines.append(
            f"| {case['case_id']} | {case['category']} | {'yes' if case['passed'] else 'no'} | "
            f"{'yes' if case['refusal'] else 'no'} | {case.get('latency_ms') or '—'} | {case.get('sources_count', 0)} | {preview} |"
        )
    lines.append("")
    lines.append(
        "> Scoring is heuristic: guardrail expectations, keyword presence from the case's `must_include` list, "
        "citation validity and non-empty answers. Human review of sample answers is still required before drawing "
        "conclusions about model quality."
    )
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="Render a Markdown report from an evaluation run")
    parser.add_argument("run", nargs="?", default=str(EVAL_DIR / "reports" / "latest.json"))
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    path = Path(args.run)
    if not path.exists():
        raise SystemExit(f"Run file not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    markdown = render(payload)
    if args.out:
        Path(args.out).write_text(markdown, encoding="utf-8")
        print(f"Report written to {args.out}")
    else:
        print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
