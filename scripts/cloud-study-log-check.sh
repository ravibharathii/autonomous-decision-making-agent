#!/usr/bin/env bash
# Opt-in, real AWS and GitHub (Slice 5b, AC-10): the whole study log journey through the API, as
# the study-planner-app role: Haiku plan and draft, AWS DynamoDB, AgentCore Gateway, the
# Identity-held token, and one real issue in the sandbox repository.
#   Cost: about $0.02 of Haiku, fractions of a cent of Gateway calls; GitHub: one issue.
#   Prints status codes, the draft source, and the issue link. Never prints the token.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tf_output() { terraform -chdir="$project_dir/infra/baseline" output -raw "$1"; }
role_arn="$(tf_output app_role_arn)"
export GATEWAY_URL="$(tf_output gateway_url)"
export STUDY_LOG_REPOSITORY="$(tf_output github_repository)"
export AGENTCORE_MEMORY_ID="$(tf_output learner_memory_id)"
read -r key secret token < <(aws sts assume-role --role-arn "$role_arn" \
  --role-session-name "study-planner-cloud-check" --duration-seconds 3600 \
  --query "Credentials.[AccessKeyId,SecretAccessKey,SessionToken]" --output text)
export AWS_ACCESS_KEY_ID="$key" AWS_SECRET_ACCESS_KEY="$secret" AWS_SESSION_TOKEN="$token"
unset AWS_PROFILE
export MODEL_PROVIDER=bedrock
export BEDROCK_MODEL_ID="${BEDROCK_MODEL_ID:-us.anthropic.claude-haiku-4-5-20251001-v1:0}"
export BEDROCK_REGION=us-east-2
export DATA_BACKEND=aws COURSE_MATERIAL_BACKEND=local LEARNER_MEMORY_BACKEND=agentcore
export COURSE_MATERIAL_DIR="$project_dir/.course-material"
export TOOLS_BACKEND=gateway
export OTEL_EXPORTER_OTLP_ENDPOINT="${OTEL_EXPORTER_OTLP_ENDPOINT:-http://127.0.0.1:4318}"

port=8010
api="http://127.0.0.1:$port"
learner="$(uuidgen | tr '[:upper:]' '[:lower:]')"
cd "$project_dir/backend"
uv run --quiet uvicorn study_planner_api.main:app --host 127.0.0.1 --port "$port" \
  >"${TMPDIR:-/tmp}/study-log-cloud-check.log" 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
for _ in $(seq 1 60); do curl -sf "$api/subjects" >/dev/null && break; sleep 0.5; done

json() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)"; }

plan="$(curl -s -X POST "$api/plans" -H "X-Learner-Id: $learner" -H "Content-Type: application/json" \
  -d '{"subject_id":"aws-bedrock-agentcore","goal":"Learn AgentCore Gateway and Identity","weekly_minutes":180,"target_weeks":4}')"
plan_id="$(json 'd["plan_id"]' <<<"$plan")"
echo "plan: $plan_id source=$(json 'd["generation"]["source"]' <<<"$plan")"
curl -s -o /dev/null -X PUT "$api/plans/$plan_id/progress/agent-fundamentals" \
  -H "X-Learner-Id: $learner" -H "Content-Type: application/json" -d '{"status":"done"}'

started=$(date +%s)
draft="$(curl -s -X POST "$api/plans/$plan_id/study-logs" -H "X-Learner-Id: $learner" \
  -H "Content-Type: application/json" -d '{"note":"Cloud check for Slice 5b"}')"
echo "draft: $(($(date +%s) - started)) s, source=$(json 'd["source"]' <<<"$draft") fallback=$(json 'd["fallback_reason"]' <<<"$draft")"
echo "title: $(json 'd["title"]' <<<"$draft")"
echo "repository: $(json 'd["repository"]' <<<"$draft")"
log_id="$(json 'd["log_id"]' <<<"$draft")"
digest="$(json 'd["content_sha256"]' <<<"$draft")"

started=$(date +%s)
sent="$(curl -s -w '\n%{http_code}' -X POST "$api/plans/$plan_id/study-logs/$log_id/decision" \
  -H "X-Learner-Id: $learner" -H "Content-Type: application/json" \
  -d "{\"decision\":\"approve\",\"content_sha256\":\"$digest\"}")"
echo "approve: HTTP $(tail -1 <<<"$sent") in $(($(date +%s) - started)) s"
echo "issue: $(head -1 <<<"$sent" | json 'd.get("issue_url") or d.get("detail", {}).get("log", {}).get("failure_reason")')"
again="$(curl -s -w '\n%{http_code}' -X POST "$api/plans/$plan_id/study-logs/$log_id/decision" \
  -H "X-Learner-Id: $learner" -H "Content-Type: application/json" \
  -d "{\"decision\":\"approve\",\"content_sha256\":\"$digest\"}")"
echo "approve again: HTTP $(tail -1 <<<"$again"), issue #$(head -1 <<<"$again" | json 'd["issue_number"]') (no second issue)"
history="$(curl -s "$api/plans/$plan_id/study-logs" -H "X-Learner-Id: $learner")"
echo "events: $(json '" -> ".join(e["type"] for e in d[0]["events"])' <<<"$history")"
if grep -q "github_pat_" "${TMPDIR:-/tmp}/study-log-cloud-check.log"; then
  echo "FAIL: a token appeared in the API log"; exit 1
fi
echo "API log: no token"
