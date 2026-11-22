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
