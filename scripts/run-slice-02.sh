#!/usr/bin/env bash
# Start DynamoDB Local, the API and the UI with a chosen model provider.
#   ./scripts/run-slice-02.sh            fake model (default, free, deterministic)
#   ./scripts/run-slice-02.sh --local    Ollama on this machine (OLLAMA_MODEL, default gemma4:latest)
#   ./scripts/run-slice-02.sh --cloud    Amazon Bedrock (requires BEDROCK_MODEL_ID; BEDROCK_REGION)
set -euo pipefail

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
    export MODEL_PROVIDER=bedrock
    : "${BEDROCK_MODEL_ID:?Set BEDROCK_MODEL_ID to a Bedrock model or inference-profile ID}"
    export BEDROCK_REGION="${BEDROCK_REGION:-us-east-2}"
    ;;
  *)
    echo "usage: $0 [--fake|--local|--cloud]" >&2
    exit 2
    ;;
esac
echo "Model provider: ${MODEL_PROVIDER} ${OLLAMA_MODEL:-}${BEDROCK_MODEL_ID:-}"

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
