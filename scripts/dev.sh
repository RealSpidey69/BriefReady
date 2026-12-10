#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
pids=()
cleanup() {
  trap - EXIT INT TERM
  for pid in "${pids[@]}"; do kill "$pid" 2>/dev/null || true; done
  wait || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
.venv/bin/uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8004 --no-access-log &
pids+=("$!")
(cd frontend && exec node node_modules/vite/bin/vite.js --host 0.0.0.0 --port 3000 --strictPort) &
pids+=("$!")
wait -n "${pids[@]}"
