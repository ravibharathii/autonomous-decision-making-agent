#!/usr/bin/env bash
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
backend_pid=""

cleanup() {
  if [[ -n "$backend_pid" ]]; then
    kill "$backend_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

cd "$project_dir"
docker compose up -d dynamodb

cd "$project_dir/backend"
uv run python scripts/create_local_table.py
uv run uvicorn study_planner_api.main:app --host 127.0.0.1 --port 8000 &
backend_pid=$!

cd "$project_dir/frontend"
npm run dev -- --hostname 127.0.0.1
