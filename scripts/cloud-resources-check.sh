#!/usr/bin/env bash
# Opt-in, real AWS (Slice 5f, AC-10): free resources through the API as the study-planner-app
# role: YouTube through the Gateway with the AgentCore Identity key, Open Library and Wikipedia
# through the tool Lambda, the plan's model picking by ID. Four plans (curated and generated) on
# four models, three topics each: 12 topics, 12 YouTube searches (1,200 of 10,000 daily units),
# then one repeat to show the stored picks. Cost: about $0.03.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tf_output() { terraform -chdir="$project_dir/infra/baseline" output -raw "$1"; }
role_arn="$(tf_output app_role_arn)"
export GATEWAY_URL="$(tf_output gateway_url)"
export STUDY_LOG_REPOSITORY="$(tf_output github_repository)"
export AGENTCORE_MEMORY_ID="$(tf_output learner_memory_id)"
export KNOWLEDGE_BASE_ID="$(tf_output knowledge_base_id)"
read -r key secret token < <(aws sts assume-role --role-arn "$role_arn" \
  --role-session-name "study-planner-resources-check" --duration-seconds 3600 \
  --query "Credentials.[AccessKeyId,SecretAccessKey,SessionToken]" --output text)
export AWS_ACCESS_KEY_ID="$key" AWS_SECRET_ACCESS_KEY="$secret" AWS_SESSION_TOKEN="$token"
unset AWS_PROFILE
export MODEL_PROVIDER=bedrock BEDROCK_REGION=us-east-2 PRICES_BACKEND=aws
export DATA_BACKEND=aws COURSE_MATERIAL_BACKEND=local LEARNER_MEMORY_BACKEND=agentcore
export COURSE_MATERIAL_DIR="$project_dir/.course-material" TOOLS_BACKEND=gateway
export PLANNER_TIMEOUT_SECONDS="${PLANNER_TIMEOUT_SECONDS:-90}"

port=8018
api="http://127.0.0.1:$port"
learner="$(uuidgen | tr '[:upper:]' '[:lower:]')"
log="${TMPDIR:-/tmp}/study-planner-resources-check.log"
cd "$project_dir/backend"
uv run --quiet uvicorn study_planner_api.main:app --host 127.0.0.1 --port "$port" >"$log" 2>&1 &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
for _ in $(seq 1 60); do curl -sf "$api/subjects" >/dev/null && break; sleep 0.5; done

post() { curl -s -w '\n%{http_code}' -X POST "$api$1" -H "X-Learner-Id: $learner" -H "Content-Type: application/json" ${2:+-d "$2"}; }
plans=(
  'us.anthropic.claude-haiku-4-5-20251001-v1:0|{"subject_id": "aws-bedrock-agentcore", "goal": "Deploy my agent to AgentCore Runtime"}'
  'qwen.qwen3-235b-a22b-2507-v1:0|{"subject_name": "Kubernetes operators", "goal": "Write and test my first operator"}'
  'us.amazon.nova-2-lite-v1:0|{"subject_name": "Music theory", "goal": "Write chord progressions for my songs"}'
  'openai.gpt-oss-120b-1:0|{"subject_name": "Sourdough baking", "goal": "Bake a reliable weekly loaf"}'
)
echo "model | topic | status | kinds found | picks | source | fallback | videos | missing | s | cost"
first_plan="" first_topic=""
for run in "${plans[@]}"; do
  model="${run%%|*}"
  body="$(python3 -c 'import json,sys; b=json.loads(sys.argv[1]); b.update(weekly_minutes=180, target_weeks=4, model_id=sys.argv[2]); print(json.dumps(b))' "${run#*|}" "$model")"
  plan="$(post /plans "$body" | sed '$d')"
  plan_id="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["plan_id"])' "$plan")"
  for topic in $(python3 -c 'import json,sys; print(" ".join(a["topic_id"] for a in json.loads(sys.argv[1])["activities"][:3]))' "$plan"); do
    started=$(date +%s)
    answer="$(post "/plans/$plan_id/topics/$topic/resources")"
    seconds=$(($(date +%s) - started))
    [ -z "$first_plan" ] && first_plan="$plan_id" first_topic="$topic"
    python3 -c '
import json, sys
text, status = sys.argv[1].rsplit("\n", 1)
r = json.loads(text)
model = sys.argv[3].split(".")[1] if sys.argv[3].startswith("us.") else sys.argv[3].split(".")[0]
if status != "200":
    print(f"{model} | {sys.argv[4]} | {status} | {r.get("detail")}")
    sys.exit()
kinds = ",".join(p["kind"] for p in r["picks"])
print(f"{model} | {sys.argv[4]} | 200 | - | {kinds} | {r["source"]} | {r["fallback_reason"]} | {r["videos"]} | {",".join(r["missing"]) or "-"} | {sys.argv[2]} | {r["cost_usd"]}")
for p in r["picks"]:
    print(f"    {p["kind"]}: {p["title"][:60]} ({p["source"][:30]}) {p["url"]}")
    print(f"      why: {p["reason"]}")
' "$answer" "$seconds" "$model" "$topic"
  done
done
started=$(date +%s)
again="$(post "/plans/$first_plan/topics/$first_topic/resources" | sed '$d')"
echo "repeat of $first_topic: $(($(date +%s) - started)) s, same picks: $(python3 -c 'import json,sys; print(bool(json.loads(sys.argv[1])["picks"]))' "$again")"
echo "search failures:"
grep -oE "resource_search_failed kind=[a-z]+ error_type=[A-Za-z]+" "$log" | sort | uniq -c || true
grep -oE "resources_found .*" "$log" | grep -oE "source=[a-z]+ missing=[a-z,]* videos=[a-z]+" | sort | uniq -c || true
