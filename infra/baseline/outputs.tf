output "app_role_arn" {
  value = aws_iam_role.app.arn
}

output "table_name" {
  value = aws_dynamodb_table.plans.name
}

output "region" {
  value = var.region
}

output "admin_role_arn" {
  value = aws_iam_role.admin.arn
}

output "documents_bucket" {
  value = aws_s3_bucket.documents.bucket
}

output "knowledge_base_id" {
  value = aws_bedrockagent_knowledge_base.courses.id
}

output "data_source_id" {
  value = aws_bedrockagent_data_source.documents.data_source_id
}

output "learner_memory_id" {
  value = aws_bedrockagentcore_memory.learners.id
}

output "gateway_url" {
  value = aws_bedrockagentcore_gateway.tools.gateway_url
}

# --- Slice 5b ---
output "github_repository" {
  description = "owner/repo shown to the learner; the target's paths use the same variables."
  value       = "${var.github_owner}/${var.github_repo}"
}

output "github_credential_provider" {
  value = aws_bedrockagentcore_api_key_credential_provider.github.name
}

output "github_secret_arn" {
  description = "The Secrets Manager secret AgentCore Identity created for the token (ARN only)."
  value       = aws_bedrockagentcore_api_key_credential_provider.github.api_key_secret_arn[0].secret_arn
}

output "gateway_workload_identity" {
  value = element(split("/", aws_bedrockagentcore_gateway.tools.workload_identity_details[0].workload_identity_arn), 3)
}

output "youtube_credential_provider" {
  value = aws_bedrockagentcore_api_key_credential_provider.youtube.name
}

output "youtube_secret_arn" {
  description = "The secret AgentCore Identity keeps the YouTube key in (only the gateway role may read it)."
  value       = aws_bedrockagentcore_api_key_credential_provider.youtube.api_key_secret_arn[0].secret_arn
}

output "guardrail_id" {
  description = "The Study Planner guardrail (Slice 6b), for GUARDRAIL_ID."
  value       = aws_bedrock_guardrail.study_planner.guardrail_id
}

output "guardrail_version" {
  description = "The guardrail's published version, for GUARDRAIL_VERSION."
  value       = aws_bedrock_guardrail_version.study_planner.version
}

output "api_url" {
  description = "The hosted API's function URL (Slice 7): IAM auth, reach it through scripts/cloud-proxy.sh."
  value       = aws_lambda_function_url.api.function_url
}

output "agent_runtime_arn" {
  description = "The agents' AgentCore Runtime (Slice 7)."
  value       = aws_bedrockagentcore_agent_runtime.agents.agent_runtime_arn
}
