#!/usr/bin/env bash
set -euo pipefail

export MODEL_PROVIDER=fake

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

cd "$project_dir"
docker compose up -d dynamodb

cd "$project_dir/backend"
uv run python scripts/create_local_table.py
uv run ruff check .
uv run mypy
uv run pytest --cov --cov-branch --cov-fail-under=100

cd "$project_dir/frontend"
npm audit --audit-level=high
npm run lint
npm run typecheck
npm test
npm run build
npm run test:e2e
