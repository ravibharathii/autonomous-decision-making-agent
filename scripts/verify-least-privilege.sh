#!/usr/bin/env bash
# Opt-in, real AWS. Proves the two roles can do their own job and nothing else.
#   AC-03 (3a): the app role reaches its table; an unapproved model and other tables are denied.
#   AC-02 (3b): the app role may only Retrieve from our Knowledge Base; the admin role may only
#               manage documents and ingestion. Cost: one Retrieve query (fractions of a cent).
#   AC-08 (4b): the app role may write events to and search our AgentCore Memory, never manage it;
#               the admin role may not touch it. Cost: one 12 KB event and one retrieval (< $0.001).
#   AC-08 (4c): the app role may update items in its own table (the version pointer), no other.
#   AC-06 (5a): the app role reaches course search only through the tool Gateway: Retrieve is now
#               denied, InvokeGateway allowed, the tool Lambda cannot be invoked directly; the
#               admin role cannot use the Gateway. Cost: two MCP initialize calls (< $0.0001).
#   AC-02 (5c): the app role may invoke every model in model_catalog.json (one 5-token Converse
#               each, under $0.001 in total) and read public prices; Sonnet stays denied.
#   AC-07 (5b): neither the app nor the admin role can read the GitHub token: GetResourceApiKey,
#               GetWorkloadAccessToken and the token's secret are denied (only the gateway role,
#               checked by infra tests, may). No value is ever printed. Cost: none.
#   AC-09 (5f): the same for the YouTube key: its secret is denied to both roles. Cost: none.
#   AC-04 (7):  the hosted API role may invoke only our runtime; the agents role has models but no
#               data (IAM policy simulator: these roles trust only Lambda and AgentCore).
#   AC-01 (6b): the app role may apply only our guardrail; another guardrail and the admin role
#               are denied (one check of 20 characters, a fraction of a cent).
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tf_output() { terraform -chdir="$project_dir/infra/baseline" output -raw "$1"; }
app_role="$(tf_output app_role_arn)"
admin_role="$(tf_output admin_role_arn)"
knowledge_base="$(tf_output knowledge_base_id)"
data_source="$(tf_output data_source_id)"
bucket="$(tf_output documents_bucket)"
memory="$(tf_output learner_memory_id)"
gateway_url="$(tf_output gateway_url)"
guardrail_id="$(tf_output guardrail_id)"  # Slice 6b
guardrail_version="$(tf_output guardrail_version)"
github_provider="$(tf_output github_credential_provider)"
github_secret="$(tf_output github_secret_arn)"
youtube_secret="$(tf_output youtube_secret_arn)"
gateway_workload="$(tf_output gateway_workload_identity)"
region=us-east-2
other_knowledge_base="ZZZZZZZZZZ"
failures=0

use_role() {
  local credentials
  credentials="$(env -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN \
    aws sts assume-role --role-arn "$1" --role-session-name "study-planner-least-privilege" \
    --query "Credentials.[AccessKeyId,SecretAccessKey,SessionToken]" --output text)"
  read -r AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN <<<"$credentials"
  export AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY AWS_SESSION_TOKEN
  unset AWS_PROFILE
  echo "== $(aws sts get-caller-identity --query Arn --output text | sed -E 's/[0-9]{12}/<account>/')"
}

expect_allowed() {
  local label="$1"; shift
  if output="$("$@" 2>&1)"; then
    echo "PASS  $label: allowed"
  else
    echo "FAIL  $label: ${output:0:200}"; failures=$((failures + 1))
  fi
}

expect_denied() {
  local label="$1"; shift
  if output="$("$@" 2>&1)"; then
    echo "FAIL  $label: allowed"; failures=$((failures + 1))
  elif grep -q "AccessDenied" <<<"$output"; then
    echo "PASS  $label: $(grep -o 'is not authorized to perform: [a-z0-9:A-Z-]*' <<<"$output" | head -1)"
  else
    echo "FAIL  $label: unexpected error: ${output:0:200}"; failures=$((failures + 1))
  fi
}

retrieve() {
  aws bedrock-agent-runtime retrieve --region "$region" --knowledge-base-id "$1" \
    --retrieval-query text=runtime --query "length(retrievalResults)"
}
converse() {
  aws bedrock-runtime converse --region "$region" --model-id us.anthropic.claude-sonnet-4-6 \
    --messages '[{"role":"user","content":[{"text":"hi"}]}]' --inference-config maxTokens=5
}
query_learner_plans() {
  aws dynamodb query --region "$region" --table-name study-planner --index-name plans-by-learner \
    --key-condition-expression "GSI1PK = :pk" \
    --expression-attribute-values '{":pk":{"S":"LEARNER#least-privilege-probe"}}' --query Count
}
# UpdateItem on a key that does not exist, guarded by attribute_exists: an allowed role gets
# ConditionalCheckFailedException and nothing is ever written; a denied role gets AccessDenied.
update_item() {
  if output="$(aws dynamodb update-item --region "$region" --table-name "$1" \
    --key '{"PK":{"S":"PLAN#least-privilege-probe"},"SK":{"S":"META"}}' \
    --update-expression "SET latest_version = :v" --condition-expression "attribute_exists(PK)" \
    --expression-attribute-values '{":v":{"N":"2"}}' 2>&1)" \
    || grep -q "ConditionalCheckFailedException" <<<"$output"; then
    return 0
  fi
  echo "$output"
  return 1
}
probe_actor="least-privilege-probe"
create_event() {
  aws bedrock-agentcore create-event --region "$region" --memory-id "$memory" \
    --actor-id "$probe_actor" --session-id probe --event-timestamp "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    --payload '[{"conversational":{"content":{"text":"least-privilege probe"},"role":"USER"}}]' \
    --query event.eventId --output text
}
retrieve_memories() {
  aws bedrock-agentcore retrieve-memory-records --region "$region" --memory-id "$memory" \
    --namespace "/learners/$probe_actor/preferences" \
    --search-criteria searchQuery=preferences,topK=1 --query "length(memoryRecordSummaries)"
}
# A memory ID that does not exist: IAM is checked first, so a role without the action is denied,
# and a mistake in the policy could never delete the real memory.
delete_memory() {
  aws bedrock-agentcore-control delete-memory --region "$region" --memory-id "probe_none-abcdefghij"
}
gateway_probe() {
  (cd "$project_dir/backend" && uv run --quiet python scripts/gateway_probe.py "$gateway_url")
}
invoke_tool_lambda() {
  aws lambda invoke --region "$region" --function-name study-planner-tools \
    --payload '{}' --cli-binary-format raw-in-base64-out /dev/null
}
# The token's secret: --query ARN, so even a wrongly allowed read would never print the value.
read_github_secret() {
  aws secretsmanager get-secret-value --region "$region" --secret-id "$github_secret" --query ARN
}
read_youtube_secret() {
  aws secretsmanager get-secret-value --region "$region" --secret-id "$youtube_secret" --query ARN
}
# Rejected as "Invalid workload access token" before IAM is checked: the barrier is that the role
# cannot get a workload access token at all (get_workload_token, an IAM denial).
get_github_key() {
  aws bedrock-agentcore get-resource-api-key --region "$region" \
    --workload-identity-token least-privilege-probe \
    --resource-credential-provider-name "$github_provider" --query "length(apiKey)"
}
get_workload_token() {
  aws bedrock-agentcore get-workload-access-token --region "$region" \
    --workload-name "$gateway_workload" --query "length(workloadAccessToken)"
}
catalog_models="$(python3 -c 'import json,sys; print(" ".join(m["model_id"] for m in json.load(open(sys.argv[1]))["models"]))' "$project_dir/backend/src/study_planner_api/model_catalog.json")"
converse_model() {
  aws bedrock-runtime converse --region "$region" --model-id "$1" \
    --messages '[{"role":"user","content":[{"text":"hi"}]}]' --inference-config maxTokens=5 \
    --query "usage.outputTokens"
}
read_prices() {
  aws pricing get-products --region us-east-1 --service-code AmazonBedrock --max-items 1 \
    --filters Type=TERM_MATCH,Field=regionCode,Value=us-east-2 --query "length(PriceList)"
}
probe_file="$(mktemp)"
trap 'rm -f "$probe_file"' EXIT
echo "least-privilege probe" > "$probe_file"

# Slice 6b: ApplyGuardrail on our guardrail is allowed; any other guardrail is denied.
apply_guardrail() {
  aws bedrock-runtime apply-guardrail --region "$region" --guardrail-identifier "$1" \
    --guardrail-version "$2" --source INPUT --content '[{"text":{"text":"least-privilege probe"}}]' \
    --query action
}
# Bedrock checks that a guardrail exists before IAM, so another guardrail is proved denied with the
# IAM policy simulator (as the owner, before switching roles).
simulated_decision() {
  aws iam simulate-principal-policy --policy-source-arn "$app_role" \
    --action-names bedrock:ApplyGuardrail --resource-arns "$1" \
    --query "EvaluationResults[0].EvalDecision" --output text
}
account="$(aws sts get-caller-identity --query Account --output text)"
other_guardrail="arn:aws:bedrock:$region:$account:guardrail/abcd1234efgh"
decision="$(simulated_decision "$other_guardrail")"
if [ "$decision" = "implicitDeny" ]; then
  echo "PASS  app: apply another guardrail: $decision (IAM policy simulator)"
else
  echo "FAIL  app: apply another guardrail: $decision"; failures=$((failures + 1))
fi
# Slice 7: the hosted roles can only be assumed by Lambda and AgentCore, so the simulator checks
# them (as the owner, before switching roles).
simulate() {  # role-arn action resource expected label
  local got
  got="$(aws iam simulate-principal-policy --policy-source-arn "$1" --action-names "$2" \
    --resource-arns "$3" --query "EvaluationResults[0].EvalDecision" --output text)"
  if [ "$got" = "$4" ]; then
    echo "PASS  $5: $got (IAM policy simulator)"
  else
    echo "FAIL  $5: $got"; failures=$((failures + 1))
  fi
}
api_role="arn:aws:iam::$account:role/study-planner-api"
agents_role="arn:aws:iam::$account:role/study-planner-agents"
runtime_arn="$(tf_output agent_runtime_arn)"
table_arn="arn:aws:dynamodb:$region:$account:table/study-planner"
haiku_profile="arn:aws:bedrock:$region:$account:inference-profile/us.anthropic.claude-haiku-4-5-20251001-v1:0"
other_runtime="arn:aws:bedrock-agentcore:$region:$account:runtime/someone_else-abcdefghij"
simulate "$api_role" bedrock-agentcore:InvokeAgentRuntime "$runtime_arn" allowed \
  "api: invoke our agent runtime"
simulate "$api_role" bedrock-agentcore:InvokeAgentRuntime "$other_runtime" implicitDeny \
  "api: invoke another agent runtime"
simulate "$api_role" dynamodb:PutItem "$table_arn" allowed "api: write its plan table"
simulate "$agents_role" bedrock:InvokeModel "$haiku_profile" allowed "agents: invoke a catalog model"
simulate "$agents_role" dynamodb:GetItem "$table_arn" implicitDeny "agents: read the plan table"
simulate "$agents_role" bedrock:ApplyGuardrail "$other_guardrail" implicitDeny \
  "agents: apply a guardrail"
simulate "$agents_role" bedrock-agentcore:InvokeAgentRuntime "$runtime_arn" implicitDeny \
  "agents: invoke an agent runtime"
use_role "$app_role"
expect_allowed "app: apply the Study Planner guardrail" \
  apply_guardrail "$guardrail_id" "$guardrail_version"
expect_allowed "app: approved table study-planner" \
  aws dynamodb describe-table --region "$region" --table-name study-planner
expect_denied "app: unapproved model Claude Sonnet 4.6" converse
for model in $catalog_models; do
  expect_allowed "app: catalog model $model" converse_model "$model"
done
expect_allowed "app: read public Bedrock prices" read_prices
expect_denied "app: another DynamoDB table" \
  aws dynamodb describe-table --region "$region" --table-name some-other-table
expect_denied "app: listing all tables" aws dynamodb list-tables --region "$region"
expect_allowed "app: Query the plans-by-learner index" query_learner_plans
expect_denied "app: Scan the plan table" \
  aws dynamodb scan --region "$region" --table-name study-planner --max-items 1
expect_denied "app: Retrieve from our Knowledge Base (only via the Gateway)" retrieve "$knowledge_base"
expect_allowed "app: call the tool Gateway (signed MCP initialize)" gateway_probe
expect_denied "app: invoke the tool Lambda directly" invoke_tool_lambda
expect_denied "app: Retrieve from another Knowledge Base" retrieve "$other_knowledge_base"
expect_denied "app: upload a document" \
  aws s3api put-object --bucket "$bucket" --key "probe/least-privilege.txt" --body "$probe_file"
expect_denied "app: start an ingestion" aws bedrock-agent start-ingestion-job --region "$region" \
  --knowledge-base-id "$knowledge_base" --data-source-id "$data_source"
expect_allowed "app: update an item in its table (no write: condition fails)" \
  update_item study-planner
expect_denied "app: update an item in another table" update_item some-other-table
expect_allowed "app: write an event to the learner memory" create_event
expect_allowed "app: search the learner memory" retrieve_memories
expect_denied "app: delete a memory resource" delete_memory
expect_denied "app: read the GitHub token's secret" read_github_secret
expect_denied "app: fetch the GitHub API key (refused: no workload token)" get_github_key
expect_denied "app: get the gateway's workload access token" get_workload_token
expect_denied "app: read the YouTube key's secret" read_youtube_secret

use_role "$admin_role"
expect_denied "admin: apply the Study Planner guardrail" \
  apply_guardrail "$guardrail_id" "$guardrail_version"
expect_allowed "admin: list ingestion jobs" aws bedrock-agent list-ingestion-jobs \
  --region "$region" --knowledge-base-id "$knowledge_base" --data-source-id "$data_source"
expect_denied "admin: invoke a chat model" converse
expect_denied "admin: invoke a catalog model" converse_model "deepseek.v3.2"
expect_denied "admin: Retrieve from our Knowledge Base" retrieve "$knowledge_base"
expect_denied "admin: Retrieve from another Knowledge Base" retrieve "$other_knowledge_base"
expect_denied "admin: read the plan table" \
  aws dynamodb describe-table --region "$region" --table-name study-planner
expect_denied "admin: Query the plans-by-learner index" query_learner_plans
expect_denied "admin: write an event to the learner memory" create_event
expect_denied "admin: call the tool Gateway" gateway_probe
expect_denied "admin: read the GitHub token's secret" read_github_secret
expect_denied "admin: fetch the GitHub API key (refused: no workload token)" get_github_key
expect_denied "admin: get the gateway's workload access token" get_workload_token
expect_denied "admin: read the YouTube key's secret" read_youtube_secret

exit "$failures"
