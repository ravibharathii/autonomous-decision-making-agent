#!/usr/bin/env bash
# Opt-in, real AWS (Slice 5d, AC-08): goal-shaped plans through the API as the study-planner-app
# role. Five goals on the default model (native structured outputs), and two goals each on Nova 2
# Lite and gpt-oss-120b (Strands structured output) and Qwen3 235B (native). Cost: about $0.10.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tf_output() { terraform -chdir="$project_dir/infra/baseline" output -raw "$1"; }
role_arn="$(tf_output app_role_arn)"
export GATEWAY_URL="$(tf_output gateway_url)"
export STUDY_LOG_REPOSITORY="$(tf_output github_repository)"
export AGENTCORE_MEMORY_ID="$(tf_output learner_memory_id)"
export KNOWLEDGE_BASE_ID="$(tf_output knowledge_base_id)"
read -r key secret token < <(aws sts assume-role --role-arn "$role_arn" \
  --role-session-name "study-planner-goal-check" --duration-seconds 3600 \
  --query "Credentials.[AccessKeyId,SecretAccessKey,SessionToken]" --output text)
export AWS_ACCESS_KEY_ID="$key" AWS_SECRET_ACCESS_KEY="$secret" AWS_SESSION_TOKEN="$token"
unset AWS_PROFILE
export MODEL_PROVIDER=bedrock BEDROCK_REGION=us-east-2 PRICES_BACKEND=aws
export DATA_BACKEND=aws COURSE_MATERIAL_BACKEND=local LEARNER_MEMORY_BACKEND=agentcore
export COURSE_MATERIAL_DIR="$project_dir/.course-material" TOOLS_BACKEND=gateway
export PLANNER_TIMEOUT_SECONDS="${PLANNER_TIMEOUT_SECONDS:-90}"

port=8016
api="http://127.0.0.1:$port"
learner="$(uuidgen | tr '[:upper:]' '[:lower:]')"
log="${TMPDIR:-/tmp}/study-planner-goal-check.log"
cd "$project_dir/backend"
uv run --quiet uvicorn study_planner_api.main:app --host 127.0.0.1 --port "$port" >"$log" 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
for _ in $(seq 1 60); do curl -sf "$api/subjects" >/dev/null && break; sleep 0.5; done

haiku="us.anthropic.claude-haiku-4-5-20251001-v1:0"
runs=(
  "$haiku|Learn AgentCore Gateway"
  "$haiku|Secure the API keys my agent uses to call other services"
  "$haiku|Remember each user's preferences across sessions"
  "$haiku|Deploy my agent to production"
  "$haiku|Learn everything about AgentCore"
  "us.amazon.nova-2-lite-v1:0|Learn AgentCore Gateway"
  "us.amazon.nova-2-lite-v1:0|Remember each user's preferences across sessions"
  "openai.gpt-oss-120b-1:0|Learn AgentCore Gateway"
  "openai.gpt-oss-120b-1:0|Remember each user's preferences across sessions"
  "qwen.qwen3-235b-a22b-2507-v1:0|Learn AgentCore Gateway"
  "qwen.qwen3-235b-a22b-2507-v1:0|Secure the API keys my agent uses to call other services"
)
echo "model | goal | focus | method | source | fallback | topics | cited | plan s | cost"
for run in "${runs[@]}"; do
  model="${run%%|*}"
  goal="${run#*|}"
  body="$(python3 -c 'import json,sys; print(json.dumps({"subject_id": "aws-bedrock-agentcore", "goal": sys.argv[1], "weekly_minutes": 180, "target_weeks": 4, "model_id": sys.argv[2]}))' "$goal" "$model")"
  started=$(date +%s)
  plan="$(curl -s -X POST "$api/plans" -H "X-Learner-Id: $learner" -H "Content-Type: application/json" -d "$body")"
  seconds=$(($(date +%s) - started))
  python3 -c '
import json, sys
p = json.loads(sys.argv[1]); f = p["focus"]; g = p["generation"]
cited = sum(1 for a in p["activities"] if a["citations"])
model = p["model_id"].split(".")[1] if p["model_id"].startswith("us.") else p["model_id"].split(".")[0]
print(f"{model} | {sys.argv[3][:34]} | {f["topic_id"]} | {f["method"]} | {f["source"]} | {f["fallback_reason"]} | {len(p["activities"])} | {cited} | {sys.argv[2]} | {g["cost_usd"]}")
print(f"    reason: {f["reason"]}")
' "$plan" "$seconds" "$goal"
done
grep -oE "focus_error error_type=[A-Za-z]+" "$log" | sort | uniq -c || true
