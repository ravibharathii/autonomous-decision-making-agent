#!/usr/bin/env bash
# Slice 7: after a deploy, wait until the agent runtime is READY (a new version takes a minute).
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
arn="$(terraform -chdir="$project_dir/infra/baseline" output -raw agent_runtime_arn)"
id="${arn##*/}"
sleep 15  # an update starts a moment after apply; do not read the old version as READY
for _ in $(seq 1 60); do
  status="$(aws bedrock-agentcore-control get-agent-runtime --region us-east-2 \
    --agent-runtime-id "$id" --query status --output text)"
  echo "agent runtime $id: $status"
  if [ "$status" = "READY" ]; then
    # The runtime made its own log group: keep 7 days, like every other log (ADR 0003).
    aws logs put-retention-policy --region us-east-2 \
      --log-group-name "/aws/bedrock-agentcore/runtimes/${id}-DEFAULT" --retention-in-days 7
    echo "log retention: 7 days"
    exit 0
  fi
  case "$status" in *FAILED*) exit 1 ;; esac
  sleep 5
done
exit 1
