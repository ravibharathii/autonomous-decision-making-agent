# --- Slice 5a: read-only tools behind AgentCore Gateway ------------------------------------------
# App --(MCP over HTTPS, SigV4 with the app role)--> Gateway (IAM inbound auth)
#     --(gateway role)--> Lambda study-planner-tools --> Knowledge Base Retrieve | What's New feed
# The tool schemas must match ALLOWED_TOOLS in backend/src/study_planner_api/tool_gateway.py and
# the subjects must match the configured curricula (both checked by tests).

locals {
  subjects = ["aws-bedrock-agentcore", "azure-ai-foundry"]
}

data "archive_file" "tools" {
  type        = "zip"
  source_dir  = "${path.module}/../../backend/src"
  excludes    = ["study_planner_api", "study_planner_infra", "**/__pycache__", "**/__pycache__/**", "**/*.pyc"]
  output_path = "${path.module}/build/study-planner-tools.zip"
}

resource "aws_cloudwatch_log_group" "tools" {
  #checkov:skip=CKV_AWS_158:Customer-managed KMS keys are banned by ADR 0002.
  #checkov:skip=CKV_AWS_338:ADR 0003 keeps logs for 7 days, not a year.
  name              = "/aws/lambda/study-planner-tools"
  retention_in_days = 7
}

resource "aws_iam_role" "tools" {
  name                 = "study-planner-tools"
  description          = "Run by the tool Lambda: Retrieve from our Knowledge Base and write its own logs."
  max_session_duration = 3600
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy" "tools" {
  name = "study-planner-tools"
  role = aws_iam_role.tools.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid      = "SearchCourseMaterialOnly"
        Effect   = "Allow"
        Action   = ["bedrock:Retrieve"]
        Resource = aws_bedrockagent_knowledge_base.courses.arn
      },
      {
        Sid      = "OwnLogsOnly"
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "${aws_cloudwatch_log_group.tools.arn}:*"
      }
    ]
  })
}

resource "aws_lambda_function" "tools" {
  #checkov:skip=CKV_AWS_115:New accounts have a small concurrency quota; cost is bounded by the agent's tool-call limits.
  #checkov:skip=CKV_AWS_116:Invoked synchronously by the Gateway; errors return to the caller, nothing to dead-letter.
  #checkov:skip=CKV_AWS_117:Needs the public internet for the AWS What's New feed, Open Library and Wikipedia; a VPC would need a NAT gateway (banned by ADR 0002).
  #checkov:skip=CKV_AWS_173:Environment variables hold resource IDs, not secrets; customer-managed KMS keys are banned by ADR 0002.
  #checkov:skip=CKV_AWS_272:No code-signing profile in this learning account; the zip is built from reviewed source by Terraform.
  #checkov:skip=CKV_AWS_50:Traced from the app side (gateway.call spans); X-Ray in the Lambda is not needed for 5a.
  function_name    = "study-planner-tools"
  description      = "Read-only tools for the Study Planner agent, served by AgentCore Gateway (Slice 5a)."
  role             = aws_iam_role.tools.arn
  handler          = "study_planner_tools.handler.lambda_handler"
  runtime          = "python3.13"
  architectures    = ["arm64"]
  memory_size      = 256
  timeout          = 10
  filename         = data.archive_file.tools.output_path
  source_code_hash = data.archive_file.tools.output_base64sha256

  environment {
    variables = {
      KNOWLEDGE_BASE_ID = aws_bedrockagent_knowledge_base.courses.id
      ALLOWED_SUBJECTS  = join(",", local.subjects)
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.tools.name
  }
}

resource "aws_iam_role" "gateway" {
  name                 = "study-planner-gateway"
  description          = "Assumed by AgentCore Gateway to invoke the tool Lambda, nothing else."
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
}

resource "aws_iam_role_policy" "gateway" {
  name = "study-planner-gateway"
  role = aws_iam_role.gateway.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Sid      = "InvokeToolLambdaOnly"
      Effect   = "Allow"
      Action   = ["lambda:InvokeFunction"]
      Resource = aws_lambda_function.tools.arn
    }]
  })
}

resource "aws_bedrockagentcore_gateway" "tools" {
  name            = "study-planner-tools"
  description     = "Read-only tools for the Study Planner agent (Slice 5a)."
  role_arn        = aws_iam_role.gateway.arn
  protocol_type   = "MCP"
  authorizer_type = "AWS_IAM"
  # Slice 5b: pass the target's HTTP status (for example GitHub's 401) through to the caller.
  # The only caller is the app role (IAM); the app keeps the status and drops the text.
  exception_level = "DEBUG"
}

resource "aws_bedrockagentcore_gateway_target" "tools" {
  name               = "study-planner-tools"
  gateway_identifier = aws_bedrockagentcore_gateway.tools.gateway_id
  description        = "The tool Lambda: course search, AWS What's New, free books and articles."

  target_configuration {
    mcp {
      lambda {
        lambda_arn = aws_lambda_function.tools.arn
        tool_schema {
          inline_payload {
            name        = "search_course_material"
            description = "Search the approved course material of one subject; returns citable passages."
            input_schema {
              type = "object"
              property {
                name        = "subject_id"
                type        = "string"
                description = "A configured subject."
                required    = true
              }
              property {
                name        = "query"
                type        = "string"
                description = "What to look for (1 to 500 characters)."
                required    = true
              }
              property {
                name        = "limit"
                type        = "integer"
                description = "Passages to return (1 to 5)."
              }
            }
          }
          inline_payload {
            name        = "book_search"
            description = "Free or borrowable books on Open Library for a topic (Slice 5f, app only)."
            input_schema {
              type = "object"
              property {
                name        = "query"
                type        = "string"
                description = "The topic and subject (1 to 100 characters)."
                required    = true
              }
            }
          }
          inline_payload {
            name        = "article_search"
            description = "Wikipedia articles for a topic (Slice 5f, app only)."
            input_schema {
              type = "object"
              property {
                name        = "query"
                type        = "string"
                description = "The topic and subject (1 to 100 characters)."
                required    = true
              }
            }
          }
          inline_payload {
            name        = "aws_whats_new"
            description = "Recent AWS What's New announcements matching a short query (last 90 days)."
            input_schema {
              type = "object"
              property {
                name        = "query"
                type        = "string"
                description = "Words to match (1 to 100 characters)."
                required    = true
              }
            }
          }
        }
      }
    }
  }

  credential_provider_configuration {
    gateway_iam_role {}
  }
}
