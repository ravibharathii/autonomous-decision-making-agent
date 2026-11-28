# --- Slice 5b: a GitHub study log, posted only after the learner approves it ---------------------
# App --(MCP, SigV4 with the app role)--> Gateway study-planner-tools --> target github-study-log
#     --(gateway role reads the token from the AgentCore Identity token vault)--> api.github.com
# The token never reaches the app, the model, logs, traces or Terraform state (api_key_wo).
# The repository is fixed in the paths below; the only label a caller may send is "study-log".
# The operation IDs must match ALLOWED_TOOLS in backend/src/study_planner_api/tool_gateway.py.

locals {
  github_issues_path = "/repos/${var.github_owner}/${var.github_repo}/issues"

  github_issue = {
    type = "object"
    properties = {
      number   = { type = "integer" }
      html_url = { type = "string" }
      title    = { type = "string" }
      body     = { type = "string", nullable = true }
    }
  }

  github_study_log_openapi = {
    openapi = "3.0.3"
    info = {
      title   = "GitHub study log"
      version = "1"
    }
    servers = [{ url = "https://api.github.com" }]
    paths = {
      (local.github_issues_path) = {
        post = {
          operationId = "create_study_log_issue"
          summary     = "Create one study log issue in the sandbox repository."
          requestBody = {
            required = true
            content = {
              "application/json" = {
                schema = {
                  type     = "object"
                  required = ["title", "body", "labels"]
                  properties = {
                    title = { type = "string", minLength = 1, maxLength = 80 }
                    body  = { type = "string", maxLength = 2100 }
                    labels = {
                      type     = "array"
                      minItems = 1
                      maxItems = 1
                      items    = { type = "string", enum = ["study-log"] }
                    }
                  }
                }
              }
            }
          }
          responses = {
            "201" = {
              description = "Created"
              content     = { "application/json" = { schema = local.github_issue } }
            }
          }
        }
        get = {
          operationId = "find_study_log_issues"
          summary     = "The newest study log issues in the sandbox repository, to reconcile a retry."
          parameters = [
            {
              name     = "labels"
              in       = "query"
              required = false
              schema   = { type = "string", enum = ["study-log"] }
            },
            {
              name     = "state"
              in       = "query"
              required = false
              schema   = { type = "string", enum = ["all"] }
            },
            {
              name     = "per_page"
              in       = "query"
              required = false
              schema   = { type = "integer", minimum = 1, maximum = 30 }
            }
          ]
          responses = {
            "200" = {
              description = "Issues, newest first"
              content = {
                "application/json" = { schema = { type = "array", items = local.github_issue } }
              }
            }
          }
        }
      }
    }
  }
}

resource "aws_bedrockagentcore_api_key_credential_provider" "github" {
  name               = "github-study-log"
  api_key_wo         = coalesce(var.github_token, local.key_not_sent)
  api_key_wo_version = var.github_token_version
}

resource "aws_bedrockagentcore_gateway_target" "github" {
  name               = "github-study-log"
  gateway_identifier = aws_bedrockagentcore_gateway.tools.gateway_id
  description        = "GitHub issues in the one sandbox repository: create a study log, find study logs."

  target_configuration {
    mcp {
      open_api_schema {
        inline_payload {
          payload = jsonencode(local.github_study_log_openapi)
        }
      }
    }
  }

  credential_provider_configuration {
    api_key {
      provider_arn              = aws_bedrockagentcore_api_key_credential_provider.github.credential_provider_arn
      credential_location       = "HEADER"
      credential_parameter_name = "Authorization"
      credential_prefix         = "Bearer"
    }
  }

  depends_on = [aws_iam_role_policy.gateway_github]
}

resource "aws_iam_role_policy" "gateway_github" {
  name = "study-planner-gateway-github"
  role = aws_iam_role.gateway.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "OwnWorkloadAccessToken"
        Effect = "Allow"
        Action = ["bedrock-agentcore:GetWorkloadAccessToken"]
        Resource = [
          aws_bedrockagentcore_gateway.tools.workload_identity_details[0].workload_identity_arn,
          "arn:aws:bedrock-agentcore:${var.region}:${local.account_id}:workload-identity-directory/default",
        ]
      },
      {
        # Authorized on the provider, the vault, the directory and the caller's workload identity
        # (each found by a denial in the 5b spike; the AWS docs example lists only the provider).
        Sid    = "GitHubStudyLogKeyOnly"
        Effect = "Allow"
        Action = ["bedrock-agentcore:GetResourceApiKey"]
        Resource = [
          aws_bedrockagentcore_api_key_credential_provider.github.credential_provider_arn,
          aws_bedrockagentcore_gateway.tools.workload_identity_details[0].workload_identity_arn,
          "arn:aws:bedrock-agentcore:${var.region}:${local.account_id}:workload-identity-directory/default",
          "arn:aws:bedrock-agentcore:${var.region}:${local.account_id}:token-vault/default",
        ]
      },
      {
        # The vault reads the token from the Secrets Manager secret it generated for the provider.
        Sid      = "GitHubStudyLogSecretOnly"
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = aws_bedrockagentcore_api_key_credential_provider.github.api_key_secret_arn[0].secret_arn
      }
    ]
  })
}
