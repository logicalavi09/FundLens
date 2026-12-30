#!/usr/bin/env bash
# Start the FundLens backend (8000) and frontend (5173) together for local development.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
API_PORT="${API_PORT:-8000}"
WEB_PORT="${WEB_PORT:-5173}"

cleanup() {
  [ -n "${API_PID:-}" ] && kill "$API_PID" 2>/dev/null || true
  [ -n "${WEB_PID:-}" ] && kill "$WEB_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

(cd "$ROOT/backend" && ../.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "$API_PORT") &
API_PID=$!
(cd "$ROOT/frontend" && VITE_PROXY_TARGET="http://127.0.0.1:$API_PORT" npm run dev -- --host 127.0.0.1 --port "$WEB_PORT") &
WEB_PID=$!

echo "API: http://127.0.0.1:$API_PORT  (docs at /docs)   Web: http://127.0.0.1:$WEB_PORT"
wait
