output "app_role_arn" {
  value = aws_iam_role.app.arn
}

output "table_name" {
  value = aws_dynamodb_table.plans.name
}

output "region" {
  value = var.region
}
