#!/usr/bin/env bash
# Opt-in, real AWS (Slice 5c, AC-08): one plan per catalog model through the API, as the
# study-planner-app role, with live Price List prices. Prints, per model: source, fallback,
# searches, model turns, citations, tokens, latency and cost. Cost: about $0.06.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tf_output() { terraform -chdir="$project_dir/infra/baseline" output -raw "$1"; }
role_arn="$(tf_output app_role_arn)"
export GATEWAY_URL="$(tf_output gateway_url)"
export STUDY_LOG_REPOSITORY="$(tf_output github_repository)"
export AGENTCORE_MEMORY_ID="$(tf_output learner_memory_id)"
read -r key secret token < <(aws sts assume-role --role-arn "$role_arn" \
  --role-session-name "study-planner-model-check" --duration-seconds 3600 \
  --query "Credentials.[AccessKeyId,SecretAccessKey,SessionToken]" --output text)
export AWS_ACCESS_KEY_ID="$key" AWS_SECRET_ACCESS_KEY="$secret" AWS_SESSION_TOKEN="$token"
unset AWS_PROFILE
export MODEL_PROVIDER=bedrock BEDROCK_REGION=us-east-2 PRICES_BACKEND=aws
export DATA_BACKEND=aws COURSE_MATERIAL_BACKEND=local LEARNER_MEMORY_BACKEND=agentcore
export COURSE_MATERIAL_DIR="$project_dir/.course-material" TOOLS_BACKEND=gateway
export PLANNER_TIMEOUT_SECONDS="${PLANNER_TIMEOUT_SECONDS:-90}"

port=8011
api="http://127.0.0.1:$port"
learner="$(uuidgen | tr '[:upper:]' '[:lower:]')"
log="${TMPDIR:-/tmp}/study-planner-model-check.log"
cd "$project_dir/backend"
uv run --quiet uvicorn study_planner_api.main:app --host 127.0.0.1 --port "$port" >"$log" 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
for _ in $(seq 1 60); do curl -sf "$api/subjects" >/dev/null && break; sleep 0.5; done

models="$(curl -s "$api/models")"
python3 -c 'import json,sys; d=json.load(sys.stdin); print("prices as of", d["prices_as_of"], "| runs on", d["runs_on"]); [print(f"  {m["label"]:<17} est ${m["estimated_plan_cost_usd"]}") for m in d["models"]]' <<<"$models"

echo "model | source | fallback | searches | turns | cited topics | tokens in/out | s | cost"
for model in $(python3 -c 'import json,sys; print(" ".join(m["model_id"] for m in json.load(sys.stdin)["models"]))' <<<"$models"); do
  started=$(date +%s)
  plan="$(curl -s -X POST "$api/plans" -H "X-Learner-Id: $learner" -H "Content-Type: application/json" \
    -d "$(printf '{"subject_id":"aws-bedrock-agentcore","goal":"Learn AgentCore Gateway and deploy an agent","weekly_minutes":180,"target_weeks":4,"model_id":"%s"}' "$model")")"
  seconds=$(($(date +%s) - started))
  python3 -c '
import json, sys
p = json.loads(sys.argv[1]); g = p["generation"]
cited = sum(1 for a in p["activities"] if a["citations"])
print(f"{p["model_id"]} | {g["source"]} | {g["fallback_reason"]} | {g["searches"]} | {g["model_turns"]} | {cited}/{len(p["activities"])} | {g["input_tokens"]}/{g["output_tokens"]} | {sys.argv[2]} | {g["cost_usd"]}")
' "$plan" "$seconds"
done
