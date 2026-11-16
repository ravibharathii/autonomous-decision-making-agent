#!/usr/bin/env bash
# Start the app with end-to-end tracing (ADR 0003).
#   ./scripts/run-slice-03a.sh            fake model, DynamoDB Local, traces to local Langfuse
#   ./scripts/run-slice-03a.sh --local    Ollama (OLLAMA_MODEL, default gemma4:latest), same as above
#   ./scripts/run-slice-03a.sh --cloud    Bedrock via the study-planner-app role, AWS DynamoDB table,
#                                         traces to Langfuse and CloudWatch / X-Ray (needs `make cloud-up`)
# Langfuse: http://localhost:3001 (login owner@study-planner.local, password in .env.observability)
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export COLLECTOR_MODE=local
export DATA_BACKEND=local

case "${1:---fake}" in
  --fake)
    export MODEL_PROVIDER=fake
    ;;
  --local)
    export MODEL_PROVIDER=ollama
    export OLLAMA_MODEL="${OLLAMA_MODEL:-gemma4:latest}"
    export PLANNER_TIMEOUT_SECONDS="${PLANNER_TIMEOUT_SECONDS:-180}"
    ;;
  --cloud)
    role_arn="$(terraform -chdir="$project_dir/infra/baseline" output -raw app_role_arn)"
    # Short-lived (1 hour) credentials for the least-privilege role; personal keys stay out of the app.
    read -r key secret token < <(aws sts assume-role --role-arn "$role_arn" \
      --role-session-name "study-planner-local" --duration-seconds 3600 \
      --query "Credentials.[AccessKeyId,SecretAccessKey,SessionToken]" --output text)
    export AWS_ACCESS_KEY_ID="$key" AWS_SECRET_ACCESS_KEY="$secret" AWS_SESSION_TOKEN="$token"
    export COLLECTOR_AWS_ACCESS_KEY_ID="$key" COLLECTOR_AWS_SECRET_ACCESS_KEY="$secret"
    export COLLECTOR_AWS_SESSION_TOKEN="$token"
    unset AWS_PROFILE
    export MODEL_PROVIDER=bedrock
    export BEDROCK_MODEL_ID="${BEDROCK_MODEL_ID:-us.anthropic.claude-haiku-4-5-20251001-v1:0}"
    export BEDROCK_REGION="${BEDROCK_REGION:-us-east-2}"
    export DATA_BACKEND=aws
    export COLLECTOR_MODE=cloud
    echo "Assumed $role_arn until $(date -v+1H '+%H:%M' 2>/dev/null || date -d '+1 hour' '+%H:%M')"
    ;;
  *)
    echo "usage: $0 [--fake|--local|--cloud]" >&2
    exit 2
    ;;
esac

export OTEL_EXPORTER_OTLP_ENDPOINT="http://127.0.0.1:4318"
export OTEL_SEMCONV_STABILITY_OPT_IN="gen_ai_latest_experimental,gen_ai_span_attributes_only"
export TRACE_CONTENT="${TRACE_CONTENT:-true}"
echo "Model: ${MODEL_PROVIDER} | data: ${DATA_BACKEND} | traces: ${COLLECTOR_MODE} (content ${TRACE_CONTENT})"

backend_pid=""
cleanup() {
  if [[ -n "$backend_pid" ]]; then
    kill "$backend_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

cd "$project_dir"
./scripts/init-observability.sh
docker compose --env-file .env.observability --profile observability up -d --force-recreate otel-collector
docker compose --env-file .env.observability --profile observability up -d

cd "$project_dir/backend"
if [[ "$DATA_BACKEND" == "local" ]]; then
  uv run python scripts/create_local_table.py
fi
uv run uvicorn study_planner_api.main:app --host 127.0.0.1 --port 8000 &
backend_pid=$!

cd "$project_dir/frontend"
npm run dev -- --hostname 127.0.0.1
