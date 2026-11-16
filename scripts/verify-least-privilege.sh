#!/usr/bin/env bash
# AC-03 (opt-in, real AWS, no model cost): under the study-planner-app role, prove that the approved
# table is reachable and that an unapproved model and another table are denied by IAM.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
role_arn="$(terraform -chdir="$project_dir/infra/baseline" output -raw app_role_arn)"
read -r key secret token < <(aws sts assume-role --role-arn "$role_arn" \
  --role-session-name "study-planner-least-privilege" \
  --query "Credentials.[AccessKeyId,SecretAccessKey,SessionToken]" --output text)
export AWS_ACCESS_KEY_ID="$key" AWS_SECRET_ACCESS_KEY="$secret" AWS_SESSION_TOKEN="$token"
unset AWS_PROFILE
region=us-east-2
failures=0

expect_denied() {
  local label="$1"; shift
  if output="$("$@" 2>&1)"; then
    echo "FAIL  $label: allowed"; failures=$((failures + 1))
  elif grep -q "AccessDenied" <<<"$output"; then
    echo "PASS  $label: $(grep -o 'is not authorized to perform: [a-z:A-Z]*' <<<"$output" | head -1)"
  else
    echo "FAIL  $label: unexpected error: ${output:0:200}"; failures=$((failures + 1))
  fi
}

echo "Caller: $(aws sts get-caller-identity --query Arn --output text | sed -E 's/[0-9]{12}/<account>/')"

if aws dynamodb describe-table --region "$region" --table-name study-planner \
     --query "Table.TableStatus" --output text >/dev/null; then
  echo "PASS  approved table study-planner: reachable"
else
  echo "FAIL  approved table study-planner: not reachable"; failures=$((failures + 1))
fi

expect_denied "unapproved model Claude Sonnet 4.6" \
  aws bedrock-runtime converse --region "$region" --model-id us.anthropic.claude-sonnet-4-6 \
    --messages '[{"role":"user","content":[{"text":"hi"}]}]' --inference-config maxTokens=5

expect_denied "another DynamoDB table" \
  aws dynamodb describe-table --region "$region" --table-name some-other-table

expect_denied "listing all tables" aws dynamodb list-tables --region "$region"

exit "$failures"
