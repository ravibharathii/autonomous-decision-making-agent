#!/usr/bin/env bash
# Assert that at least one "POST /plans" trace reached the local Langfuse since a start time,
# and that it contains the planner, validation and DynamoDB spans.
#   ./scripts/assert-langfuse-traces.sh 2026-11-16T03:00:00Z
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
since="$1"
set -a
# shellcheck disable=SC1091
. "$project_dir/.env.observability"
set +a

query() {
  curl -sf -u "$LANGFUSE_PUBLIC_KEY:$LANGFUSE_SECRET_KEY" "http://127.0.0.1:3001/api/public/v2/observations?$1"
}

for _ in $(seq 1 30); do
  trace_id="$(query "name=POST%20/plans&fromStartTime=$since&limit=1" \
    | python3 -c 'import json,sys; d=json.load(sys.stdin)["data"]; print(d[0]["traceId"] if d else "")')"
  [[ -n "$trace_id" ]] && break
  sleep 2
done
[[ -n "${trace_id:-}" ]] || { echo "FAIL: no POST /plans trace in Langfuse since $since"; exit 1; }

names="$(query "traceId=$trace_id&limit=100" | python3 -c 'import json,sys; print("\n".join(o["name"] for o in json.load(sys.stdin)["data"]))')"
for expected in "POST /plans" "planner.create_plan" "plan.explain" "plan.validate" "DynamoDB.TransactWriteItems"; do
  grep -qx "$expected" <<<"$names" || { echo "FAIL: trace $trace_id has no '$expected' span"; exit 1; }
done
echo "Langfuse trace $trace_id contains the API, planner, agent, validation and DynamoDB spans"
