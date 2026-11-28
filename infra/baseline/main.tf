data "aws_caller_identity" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
  # Slice 7b (D7): CI holds no third-party key. A write-only key is sent only when its *_version
  # changes, and the CI plan check (allowlist --ci) refuses any change to a credential provider,
  # so this text is never sent. Rotation stays local: make cloud-apply with the .env files.
  key_not_sent = "not-sent: CI never changes a credential provider"
}

# --- Data: the authoritative plan table (ADR 0001), on-demand billing (ADR 0002) ---------------

resource "aws_dynamodb_table" "plans" {
  #checkov:skip=CKV_AWS_119:Customer-managed KMS keys are banned by ADR 0002; AWS-owned encryption is on by default.
  name         = var.table_name
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  range_key    = "SK"

  attribute {
    name = "PK"
    type = "S"
  }
  attribute {
    name = "SK"
    type = "S"
  }
  attribute {
    name = "GSI1PK"
    type = "S"
  }
  attribute {
    name = "GSI1SK"
    type = "S"
  }

  # Slice 4a: a learner's plans, newest first. Sparse: only plan items carry GSI1PK/GSI1SK.
  # Must match backend/src/study_planner_api/table_schema.py (checked by a test).
  global_secondary_index {
    name               = "plans-by-learner"
    projection_type    = "INCLUDE"
    non_key_attributes = ["plan_id", "subject_id", "goal", "status", "created_at"]
    key_schema {
      attribute_name = "GSI1PK"
      key_type       = "HASH"
    }
    key_schema {
      attribute_name = "GSI1SK"
      key_type       = "RANGE"
    }
  }

  point_in_time_recovery {
    enabled = true
  }
}

# --- Identity: the least-privilege role the local app assumes -----------------------------------

resource "aws_iam_role" "app" {
  name                 = "study-planner-app"
  description          = "Assumed by the local Study Planner app: one Bedrock profile, one table, span export."
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { AWS = data.aws_caller_identity.current.arn }
      Action    = "sts:AssumeRole"
    }]
  })
}

# The local app role's rights; the hosted API's role (Slice 7, hosting.tf) gets the same.
locals {
  app_policy_statements = [
    {
      # Slice 5c: every model in backend/src/study_planner_api/model_catalog.json (models.tf).
      Sid      = "InvokeCatalogModelsOnly"
      Effect   = "Allow"
      Action   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
      Resource = local.catalog_model_arns
    },
    {
      # Slice 5c: public Bedrock prices for the model dropdown. GetProducts has no resources.
      Sid      = "ReadPublicPricesOnly"
      Effect   = "Allow"
      Action   = ["pricing:GetProducts"]
      Resource = "*"
    },
    {
      Sid      = "PlanTableOnly"
      Effect   = "Allow"
      Action   = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Query", "dynamodb:ConditionCheckItem", "dynamodb:DescribeTable"]
      Resource = aws_dynamodb_table.plans.arn
    },
    {
      Sid      = "QueryPlanTableIndexesOnly"
      Effect   = "Allow"
      Action   = ["dynamodb:Query"]
      Resource = "${aws_dynamodb_table.plans.arn}/index/*"
    },
    {
      # Slice 5a: course search and What's New only through the tool Gateway (no Retrieve).
      Sid      = "InvokeToolGatewayOnly"
      Effect   = "Allow"
      Action   = ["bedrock-agentcore:InvokeGateway"]
      Resource = aws_bedrockagentcore_gateway.tools.gateway_arn
    },
    {
      Sid    = "LearnerMemoryDataOnly"
      Effect = "Allow"
      Action = [
        "bedrock-agentcore:CreateEvent",
        "bedrock-agentcore:ListEvents",
        "bedrock-agentcore:DeleteEvent",
        "bedrock-agentcore:ListSessions",
        "bedrock-agentcore:RetrieveMemoryRecords",
        "bedrock-agentcore:ListMemoryRecords",
        "bedrock-agentcore:BatchDeleteMemoryRecords",
      ]
      Resource = aws_bedrockagentcore_memory.learners.arn
    },
    {
      # Slice 6b: ApplyGuardrail on our guardrail only, through the US profile's Regions.
      Sid      = "ApplyStudyPlannerGuardrailOnly"
      Effect   = "Allow"
      Action   = ["bedrock:ApplyGuardrail"]
      Resource = concat([aws_bedrock_guardrail.study_planner.guardrail_arn], local.guardrail_profile_destination_arns)
    },
    {
      Sid      = "ExportSpans"
      Effect   = "Allow"
      Action   = ["xray:PutSpans", "xray:PutTraceSegments"]
      Resource = "*"
    }
  ]
}

resource "aws_iam_role_policy" "app" {
  #checkov:skip=CKV_AWS_290:X-Ray span upload actions do not support resource-level permissions.
  #checkov:skip=CKV_AWS_355:X-Ray span upload actions do not support resource-level permissions.
  name = "study-planner-app"
  role = aws_iam_role.app.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = concat(local.app_policy_statements, [local.invoke_agent_runtime_statement])
  })
}

# --- Observability: Transaction Search (ADR 0003) -----------------------------------------------

# `aws/spans` is reserved for AWS: X-Ray creates it when Transaction Search is enabled, so it cannot
# be created here. Its 7-day retention is set by scripts/set-span-retention.sh after it exists.
locals {
  spans_log_group_arn = "arn:aws:logs:${var.region}:${local.account_id}:log-group:aws/spans"
}

resource "aws_cloudwatch_log_group" "application_signals" {
  #checkov:skip=CKV_AWS_158:Customer-managed KMS keys are banned by ADR 0002.
  #checkov:skip=CKV_AWS_338:ADR 0003 keeps traces for 7 days, not a year.
  name              = "/aws/application-signals/data"
  retention_in_days = 7
}

resource "aws_cloudwatch_log_resource_policy" "xray" {
  policy_name = "study-planner-transaction-search"
  policy_document = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "TransactionSearchXRayAccess"
      Effect    = "Allow"
      Principal = { Service = "xray.amazonaws.com" }
      Action    = ["logs:PutLogEvents", "logs:CreateLogStream"]
      Resource = [
        "${local.spans_log_group_arn}:*",
        "${aws_cloudwatch_log_group.application_signals.arn}:*",
      ]
      Condition = {
        ArnLike      = { "aws:SourceArn" = "arn:aws:xray:${var.region}:${local.account_id}:*" }
        StringEquals = { "aws:SourceAccount" = local.account_id }
      }
    }]
  })
}

resource "aws_xray_trace_segment_destination" "cloudwatch" {
  destination = "CloudWatchLogs"
  depends_on  = [aws_cloudwatch_log_resource_policy.xray]
}

resource "aws_xray_indexing_rule" "default" {
  name = "Default"
  rule {
    probabilistic {
      desired_sampling_percentage = 1
    }
  }
  depends_on = [aws_xray_trace_segment_destination.cloudwatch]
}

# --- Cost guardrail (ADR 0002) ------------------------------------------------------------------

resource "aws_budgets_budget" "monthly" {
  name         = "study-planner-monthly"
  budget_type  = "COST"
  limit_amount = tostring(var.budget_limit_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  dynamic "notification" {
    for_each = [
      { type = "ACTUAL", threshold = 80 },
      { type = "ACTUAL", threshold = 100 },
      { type = "FORECASTED", threshold = 100 },
    ]
    content {
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value.threshold
      threshold_type             = "PERCENTAGE"
      notification_type          = notification.value.type
      subscriber_email_addresses = [var.budget_email]
    }
  }
}
