#!/usr/bin/env bash
# Every Slice 3a gate with no AWS calls or cost: infrastructure checks, backend and frontend quality
# gates, browser journeys with tracing on, and a check that their traces reached local Langfuse.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export MODEL_PROVIDER=fake
export DATA_BACKEND=local
export COLLECTOR_MODE=local

cd "$project_dir"
make infra-check
./scripts/init-observability.sh
docker compose up -d dynamodb
docker compose --env-file .env.observability --profile observability up -d --force-recreate otel-collector
docker compose --env-file .env.observability --profile observability up -d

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
# Browser journeys run against an API that exports traces to the local collector.
started="$(date -u +%Y-%m-%dT%H:%M:%SZ)"
OTEL_EXPORTER_OTLP_ENDPOINT="http://127.0.0.1:4318" \
  OTEL_SEMCONV_STABILITY_OPT_IN="gen_ai_latest_experimental,gen_ai_span_attributes_only" \
  npm run test:e2e

cd "$project_dir"
./scripts/assert-langfuse-traces.sh "$started"
