# --- Slice 7: the API on Lambda, the Strands agents on AgentCore Runtime -------------------------
# One artifact (build/study-planner.zip, from scripts/package.sh) runs as both: Lambda starts
# run.sh behind the Lambda Web Adapter; the Runtime starts runtime_main.py on port 8080.
# Everything here is billed per request or per active second: $0 while idle (ADR 0002).

locals {
  slice_7         = { slice = "7" }
  artifacts       = "study-planner-artifacts-${local.account_id}-${var.region}"
  bundle_zip      = "${path.module}/../../build/study-planner.zip"
  web_adapter_arn = "arn:aws:lambda:${var.region}:753240598075:layer:LambdaAdapterLayerArm64:30"
  xray_endpoint   = "https://xray.${var.region}.amazonaws.com"
  # The hosted API and the local app role (evaluations with --target cloud) may invoke our runtime.
  invoke_agent_runtime_statement = {
    Sid    = "InvokeOurAgentRuntimeOnly"
    Effect = "Allow"
    Action = ["bedrock-agentcore:InvokeAgentRuntime"]
    Resource = [
      aws_bedrockagentcore_agent_runtime.agents.agent_runtime_arn,
      "${aws_bedrockagentcore_agent_runtime.agents.agent_runtime_arn}/runtime-endpoint/*",
    ]
  }
}

# --- Artifacts: private, versioned; every deploy is a new object version --------------------------

resource "aws_s3_bucket" "artifacts" {
  #checkov:skip=CKV_AWS_144:Cross-region replication doubles storage cost; artifacts are rebuilt from source (ADR 0002).
  #checkov:skip=CKV_AWS_145:Customer-managed KMS keys cost $1/month each and are banned by ADR 0002; SSE-S3 is used.
  #checkov:skip=CKV_AWS_18:Access logging needs a second bucket and adds cost; single-owner learning account.
  #checkov:skip=CKV2_AWS_62:Deploys are run by Terraform, not by S3 events.
  bucket        = local.artifacts
  force_destroy = true
  tags          = local.slice_7
}

resource "aws_s3_bucket_versioning" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_server_side_encryption_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_public_access_block" "artifacts" {
  bucket                  = aws_s3_bucket.artifacts.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_lifecycle_configuration" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  rule {
    id     = "keep-recent-artifacts"
    status = "Enabled"
    filter {}
    noncurrent_version_expiration {
      noncurrent_days = 30 # a month of versions to roll back to
    }
    abort_incomplete_multipart_upload {
      days_after_initiation = 1
    }
  }
}

resource "aws_s3_bucket_policy" "artifacts" {
  bucket = aws_s3_bucket.artifacts.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid       = "DenyInsecureTransport"
      Effect    = "Deny"
      Principal = "*"
      Action    = "s3:*"
      Resource  = [aws_s3_bucket.artifacts.arn, "${aws_s3_bucket.artifacts.arn}/*"]
      Condition = { Bool = { "aws:SecureTransport" = "false" } }
    }]
  })
}

resource "aws_s3_object" "bundle" {
  bucket = aws_s3_bucket.artifacts.id
  key    = "study-planner.zip"
  source = local.bundle_zip
  # Not etag: S3 gives a multipart upload an ETag that is not the MD5, so it would differ on
  # every plan (Slice 7b). source_hash is kept in state.
  source_hash = filemd5(local.bundle_zip)
  tags        = local.slice_7
}

# --- The agents: AgentCore Runtime ----------------------------------------------------------------

resource "aws_iam_role" "agents" {
  name                 = "study-planner-agents"
  description          = "Run by AgentCore Runtime: the catalog models and the tool Gateway, nothing else."
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "bedrock-agentcore.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = { StringEquals = { "aws:SourceAccount" = local.account_id } }
    }]
  })
  tags = local.slice_7
}

resource "aws_iam_role_policy" "agents" {
  #checkov:skip=CKV_AWS_290:X-Ray span upload actions do not support resource-level permissions.
  #checkov:skip=CKV_AWS_355:X-Ray span upload actions do not support resource-level permissions.
  name = "study-planner-agents"
  role = aws_iam_role.agents.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "InvokeCatalogModelsOnly"
        Effect   = "Allow"
        Action   = ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"]
        Resource = local.catalog_model_arns
      },
      {
        Sid      = "CourseSearchAndUpdatesThroughTheGatewayOnly"
        Effect   = "Allow"
        Action   = ["bedrock-agentcore:InvokeGateway"]
        Resource = aws_bedrockagentcore_gateway.tools.gateway_arn
      },
      {
        Sid      = "OwnLogsOnly"
        Effect   = "Allow"
        Action   = ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents", "logs:DescribeLogStreams"]
        Resource = "arn:aws:logs:${var.region}:${local.account_id}:log-group:/aws/bedrock-agentcore/runtimes/*"
      },
      {
        Sid      = "ExportSpans"
        Effect   = "Allow"
        Action   = ["xray:PutSpans", "xray:PutTraceSegments"]
        Resource = "*"
      }
    ]
  })
}

resource "aws_bedrockagentcore_agent_runtime" "agents" {
  agent_runtime_name = "study_planner_agents"
  description        = "The explainer, next-activity chooser and study-log drafter (Slice 7)."
  role_arn           = aws_iam_role.agents.arn

  agent_runtime_artifact {
    code_configuration {
      entry_point = ["runtime_main.py"]
      runtime     = "PYTHON_3_13"
      code {
        s3 {
          bucket     = aws_s3_bucket.artifacts.id
          prefix     = aws_s3_object.bundle.key
          version_id = aws_s3_object.bundle.version_id
        }
      }
    }
  }

  network_configuration {
    network_mode = "PUBLIC" # AWS APIs over HTTPS; no VPC, so no NAT gateway (ADR 0002)
  }

  environment_variables = {
    MODEL_PROVIDER              = "bedrock"
    BEDROCK_REGION              = var.region
    TOOLS_BACKEND               = "gateway"
    GATEWAY_URL                 = aws_bedrockagentcore_gateway.tools.gateway_url
    COURSE_MATERIAL_BACKEND     = "gateway"
    OTEL_EXPORTER_OTLP_ENDPOINT = local.xray_endpoint
    OTEL_EXPORTER_SIGV4_SERVICE = "xray"
    AWS_REGION                  = var.region
  }

  tags = local.slice_7
}

# --- The API: Lambda behind an IAM-protected function URL -----------------------------------------

resource "aws_cloudwatch_log_group" "api" {
  #checkov:skip=CKV_AWS_158:Customer-managed KMS keys are banned by ADR 0002.
  #checkov:skip=CKV_AWS_338:ADR 0003 keeps logs for 7 days, not a year.
  name              = "/aws/lambda/study-planner-api"
  retention_in_days = 7
  tags              = local.slice_7
}

# The runtime creates its own log group when it starts (/aws/bedrock-agentcore/runtimes/<id>-DEFAULT);
# scripts/wait-for-runtime.sh sets its 7-day retention after each deploy (ADR 0003).

resource "aws_iam_role" "api" {
  name                 = "study-planner-api"
  description          = "Run by the hosted API: the local app role's rights plus invoking our agent runtime."
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
  tags = local.slice_7
}

resource "aws_iam_role_policy" "api" {
  #checkov:skip=CKV_AWS_290:X-Ray span upload actions do not support resource-level permissions.
  #checkov:skip=CKV_AWS_355:X-Ray span upload actions do not support resource-level permissions.
  name = "study-planner-api"
  role = aws_iam_role.api.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = concat(local.app_policy_statements, [
      local.invoke_agent_runtime_statement,
      {
        Sid      = "OwnLogsOnly"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.api.arn}:*"
      }
    ])
  })
}

resource "aws_lambda_function" "api" {
  #checkov:skip=CKV_AWS_115:New accounts have a small concurrency quota; cost is bounded per request and by the budget alarm.
  #checkov:skip=CKV_AWS_116:Invoked synchronously through its URL; errors return to the caller, nothing to dead-letter.
  #checkov:skip=CKV_AWS_117:Calls AWS APIs and GitHub over HTTPS; a VPC would need a NAT gateway (banned by ADR 0002).
  #checkov:skip=CKV_AWS_173:Environment variables hold resource IDs, not secrets; customer-managed KMS keys are banned by ADR 0002.
  #checkov:skip=CKV_AWS_272:No code-signing profile in this learning account; the zip is built from the lock file by scripts/package.sh.
  #checkov:skip=CKV_AWS_50:The app exports its own OpenTelemetry spans to X-Ray (OTEL_EXPORTER_SIGV4_SERVICE).
  function_name     = "study-planner-api"
  description       = "The Study Planner API: FastAPI behind the Lambda Web Adapter (Slice 7)."
  role              = aws_iam_role.api.arn
  handler           = "run.sh"
  runtime           = "python3.13"
  architectures     = ["arm64"]
  memory_size       = 1024
  timeout           = 120
  s3_bucket         = aws_s3_bucket.artifacts.id
  s3_key            = aws_s3_object.bundle.key
  s3_object_version = aws_s3_object.bundle.version_id
  layers            = [local.web_adapter_arn]

  environment {
    variables = {
      AWS_LAMBDA_EXEC_WRAPPER      = "/opt/bootstrap"
      AWS_LWA_PORT                 = "8000"
      AWS_LWA_READINESS_CHECK_PATH = "/subjects"
      MODEL_PROVIDER               = "bedrock"
      BEDROCK_REGION               = var.region
      DATA_BACKEND                 = "aws"
      DYNAMODB_TABLE_NAME          = aws_dynamodb_table.plans.name
      COURSE_MATERIAL_BACKEND      = "gateway"
      LEARNER_MEMORY_BACKEND       = "agentcore"
      AGENTCORE_MEMORY_ID          = aws_bedrockagentcore_memory.learners.id
      TOOLS_BACKEND                = "gateway"
      GATEWAY_URL                  = aws_bedrockagentcore_gateway.tools.gateway_url
      STUDY_LOG_REPOSITORY         = "${var.github_owner}/${var.github_repo}"
      PRICES_BACKEND               = "aws"
      GUARDRAIL_MODE               = "enforce"
      GUARDRAIL_ID                 = aws_bedrock_guardrail.study_planner.guardrail_id
      GUARDRAIL_VERSION            = aws_bedrock_guardrail_version.study_planner.version
      AGENTS_BACKEND               = "runtime"
      AGENT_RUNTIME_ARN            = aws_bedrockagentcore_agent_runtime.agents.agent_runtime_arn
      PLANNER_TIMEOUT_SECONDS      = "90"
      OTEL_EXPORTER_OTLP_ENDPOINT  = local.xray_endpoint
      OTEL_EXPORTER_SIGV4_SERVICE  = "xray"
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.api.name
  }

  tags = local.slice_7
}

resource "aws_lambda_function_url" "api" {
  function_name      = aws_lambda_function.api.function_name
  authorization_type = "AWS_IAM" # no sign-in until Slice 8: only signed requests (the proxy)
  invoke_mode        = "BUFFERED"
}
