#!/usr/bin/env bash
# Slice 6a: run the evaluation suites. Arguments pass through to python -m study_planner_evals:
#   ./scripts/run-evals.sh --fake                  the harness on fakes, $0, no network
#   ./scripts/run-evals.sh --model haiku           every suite on Haiku, as the app role (~$0.20)
#   ./scripts/run-evals.sh --model qwen --suite focus --gate
#   ./scripts/run-evals.sh --model haiku --target cloud   the agents in AgentCore Runtime (7)
#   ./scripts/run-evals.sh --calibrate evals/results/<run>.json ...   your labels vs the judge, $0
# Real runs use the app role, the Gateway (course search) and live prices, exactly like the API.
# Reports go to backend/evals/results/ unless --results-dir is given.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
offline=false
[[ " $* " == *" --fake "* || " $* " == *" --calibrate "* ]] && offline=true
if [[ "$offline" == false ]]; then
  tf_output() { terraform -chdir="$project_dir/infra/baseline" output -raw "$1"; }
  role_arn="$(tf_output app_role_arn)"
  export GATEWAY_URL="$(tf_output gateway_url)"
  export KNOWLEDGE_BASE_ID="$(tf_output knowledge_base_id)"
  # Slice 6b: the guardrail, in detect mode unless GUARDRAIL_MODE says otherwise.
  export GUARDRAIL_ID="$(tf_output guardrail_id)" GUARDRAIL_VERSION="$(tf_output guardrail_version)"
  export GUARDRAIL_MODE="${GUARDRAIL_MODE:-detect}"
  # Slice 7: --target cloud runs the Strands agents in the hosted AgentCore Runtime.
  if [[ " $* " == *" --target cloud "* ]]; then
    export AGENTS_BACKEND=runtime AGENT_RUNTIME_ARN="$(tf_output agent_runtime_arn)"
  fi
  read -r key secret token < <(aws sts assume-role --role-arn "$role_arn" \
    --role-session-name "study-planner-evals" --duration-seconds 3600 \
    --query "Credentials.[AccessKeyId,SecretAccessKey,SessionToken]" --output text)
  export AWS_ACCESS_KEY_ID="$key" AWS_SECRET_ACCESS_KEY="$secret" AWS_SESSION_TOKEN="$token"
  unset AWS_PROFILE
  export MODEL_PROVIDER=bedrock BEDROCK_REGION=us-east-2 PRICES_BACKEND=aws
  export DATA_BACKEND=aws COURSE_MATERIAL_BACKEND=local TOOLS_BACKEND=gateway
  export COURSE_MATERIAL_DIR="$project_dir/.course-material"
  export PLANNER_TIMEOUT_SECONDS="${PLANNER_TIMEOUT_SECONDS:-90}"
  # Traces go to local Langfuse when the collector is running (tagged eval).
  export OTEL_EXPORTER_OTLP_ENDPOINT="${OTEL_EXPORTER_OTLP_ENDPOINT:-http://localhost:4318}"
fi
cd backend
pace=()
if [[ "$offline" == false && " $* " != *" --pace "* ]]; then
  pace=(--pace 12)  # Haiku allows 10 requests a minute on this account (Service Quotas)
fi
args=()
skip=false
for arg in "$@"; do  # --target is read here, not by the Python command
  if [[ "$skip" == true ]]; then skip=false; continue; fi
  if [[ "$arg" == "--target" ]]; then skip=true; continue; fi
  args+=("$arg")
done
exec uv run --quiet python -m study_planner_evals ${pace[@]+"${pace[@]}"} ${args[@]+"${args[@]}"}
