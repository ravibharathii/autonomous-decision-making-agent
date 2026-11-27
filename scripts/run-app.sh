#!/usr/bin/env bash
# Start the app with end-to-end tracing (ADR 0003) and the admin page (Slice 3b).
#   ./scripts/run-app.sh            fake model, DynamoDB Local, local course material, in-process
#                                   learner memory (Slice 4b; lost on restart), local Langfuse
#   ./scripts/run-app.sh --local    Ollama (OLLAMA_MODEL, default gemma4:latest), same as above
#   ./scripts/run-app.sh --cloud    Bedrock and Knowledge Base search via the study-planner-app role;
#                                   uploads and ingestion via the study-planner-admin role; AWS table;
#                                   AgentCore Memory for learner preferences (Slice 4b);
#                                   course search and What's New via AgentCore Gateway (Slice 5a);
#                                   study logs posted to the GitHub sandbox via the Gateway (5b);
#                                   the model dropdown with live Price List prices (5c);
#                                   traces to Langfuse and CloudWatch / X-Ray (needs `make cloud-up`)
# Langfuse: http://localhost:3001 (login owner@study-planner.local, password in .env.observability)
# Admin:    http://127.0.0.1:3000/admin (token: grep ADMIN_TOKEN .env.admin)
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export COLLECTOR_MODE=local
export DATA_BACKEND=local
export COURSE_MATERIAL_BACKEND=local
export COURSE_MATERIAL_DIR="$project_dir/.course-material"
export LEARNER_MEMORY_BACKEND=local
export TOOLS_BACKEND=local  # --fake and --local: study logs go to an in-process fake GitHub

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
    # Read every Terraform output first: once a role is assumed, its credentials cannot read state.
    tf_output() { terraform -chdir="$project_dir/infra/baseline" output -raw "$1"; }
    role_arn="$(tf_output app_role_arn)"
    admin_role_arn="$(tf_output admin_role_arn)"
    KNOWLEDGE_BASE_ID="$(tf_output knowledge_base_id)"
    DATA_SOURCE_ID="$(tf_output data_source_id)"
    DOCUMENTS_BUCKET="$(tf_output documents_bucket)"
    AGENTCORE_MEMORY_ID="$(tf_output learner_memory_id)"
    GATEWAY_URL="$(tf_output gateway_url)"
    STUDY_LOG_REPOSITORY="$(tf_output github_repository)"
    GUARDRAIL_ID="$(tf_output guardrail_id)"  # Slice 6b
    GUARDRAIL_VERSION="$(tf_output guardrail_version)"
    # Assume both roles with the owner's credentials before exporting either.
    # Admin actions (uploads, ingestion) use a second, separate role (Slice 3b, AC-02).
    read -r admin_key admin_secret admin_token < <(aws sts assume-role \
      --role-arn "$admin_role_arn" --role-session-name "study-planner-admin" \
      --duration-seconds 3600 \
      --query "Credentials.[AccessKeyId,SecretAccessKey,SessionToken]" --output text)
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
    export ADMIN_AWS_ACCESS_KEY_ID="$admin_key" ADMIN_AWS_SECRET_ACCESS_KEY="$admin_secret"
    export ADMIN_AWS_SESSION_TOKEN="$admin_token"
    export COURSE_MATERIAL_BACKEND=aws
    export KNOWLEDGE_BASE_ID DATA_SOURCE_ID DOCUMENTS_BUCKET
    export LEARNER_MEMORY_BACKEND=agentcore AGENTCORE_MEMORY_ID
    export TOOLS_BACKEND=gateway GATEWAY_URL STUDY_LOG_REPOSITORY
    export PRICES_BACKEND=aws  # Slice 5c: live Bedrock prices for the model dropdown
    # Slice 6b: Bedrock Guardrails at the edges; enforce blocks and masks, detect only records.
    # Enforced since the detect-mode evaluation flagged 0 of the benign cases (D3).
    export GUARDRAIL_ID GUARDRAIL_VERSION GUARDRAIL_MODE="${GUARDRAIL_MODE:-enforce}"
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
echo "Guardrail: ${GUARDRAIL_MODE:-off}"
echo "Model: ${MODEL_PROVIDER} | data: ${DATA_BACKEND} | course material: ${COURSE_MATERIAL_BACKEND} | memory: ${LEARNER_MEMORY_BACKEND} | tools: ${TOOLS_BACKEND}"
echo "Traces: ${COLLECTOR_MODE} (content ${TRACE_CONTENT}) | admin: http://127.0.0.1:3000/admin"

backend_pid=""
cleanup() {
  if [[ -n "$backend_pid" ]]; then
    kill "$backend_pid" 2>/dev/null || true
  fi
}
trap cleanup EXIT INT TERM

cd "$project_dir"
./scripts/init-observability.sh
./scripts/init-admin.sh
set -a
# shellcheck disable=SC1091
source "$project_dir/.env.admin"
set +a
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
