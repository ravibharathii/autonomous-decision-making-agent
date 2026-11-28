# --- Slice 5f: YouTube video search for free learning resources --------------------------------
# App --(MCP, SigV4 with the app role)--> Gateway study-planner-tools --> target youtube-search
#     --(gateway role reads the key from the AgentCore Identity token vault)--> www.googleapis.com
# The key never reaches the app, the model, logs, traces or Terraform state (api_key_wo). It is
# restricted to the YouTube Data API in Google Cloud. Every search parameter except the words is
# fixed by a one-value enum below; the operation ID must match ALLOWED_TOOLS in
# backend/src/study_planner_api/tool_gateway.py.

locals {
  youtube_required = ["part", "q", "type", "safeSearch", "maxResults"]

  youtube_search_openapi = {
    openapi = "3.0.3"
    info = {
      title   = "YouTube video search"
      version = "1"
    }
    servers = [{ url = "https://www.googleapis.com" }]
    paths = {
      "/youtube/v3/search" = {
        get = {
          operationId = "youtube_search"
          summary     = "Search YouTube for safe, English videos about a topic (5 results)."
          parameters = [
            {
              name     = "part"
              in       = "query"
              required = true
              schema   = { type = "string", enum = ["snippet"] }
            },
            {
              name     = "q"
              in       = "query"
              required = true
              schema   = { type = "string", minLength = 1, maxLength = 100 }
            },
            {
              name     = "type"
              in       = "query"
              required = true
              schema   = { type = "string", enum = ["video"] }
            },
            {
              name     = "safeSearch"
              in       = "query"
              required = true
              schema   = { type = "string", enum = ["strict"] }
            },
            {
              name     = "maxResults"
              in       = "query"
              required = true
              schema   = { type = "integer", minimum = 1, maximum = 5 }
            },
            {
              name     = "relevanceLanguage"
              in       = "query"
              required = false
              schema   = { type = "string", enum = ["en"] }
            }
          ]
          responses = {
            "200" = {
              description = "Matching videos"
              content = {
                "application/json" = {
                  schema = {
                    type = "object"
                    properties = {
                      items = {
                        type = "array"
                        items = {
                          type = "object"
                          properties = {
                            id = {
                              type       = "object"
                              properties = { videoId = { type = "string" } }
                            }
                            snippet = {
                              type = "object"
                              properties = {
                                title        = { type = "string" }
                                channelTitle = { type = "string" }
                                description  = { type = "string" }
                              }
                            }
                          }
                        }
                      }
                    }
                  }
                }
              }
            }
          }
        }
      }
    }
  }
}

resource "aws_bedrockagentcore_api_key_credential_provider" "youtube" {
  name               = "youtube-search"
  api_key_wo         = coalesce(var.youtube_api_key, local.key_not_sent)
  api_key_wo_version = var.youtube_api_key_version
}

resource "aws_bedrockagentcore_gateway_target" "youtube" {
  name               = "youtube-search"
  gateway_identifier = aws_bedrockagentcore_gateway.tools.gateway_id
  description        = "YouTube Data API video search with fixed safe-search parameters (Slice 5f)."

  target_configuration {
    mcp {
      open_api_schema {
        inline_payload {
          payload = jsonencode(local.youtube_search_openapi)
        }
      }
    }
  }

  credential_provider_configuration {
    api_key {
      provider_arn              = aws_bedrockagentcore_api_key_credential_provider.youtube.credential_provider_arn
      credential_location       = "QUERY_PARAMETER"
      credential_parameter_name = "key"
    }
  }

  depends_on = [aws_iam_role_policy.gateway_youtube]
}

resource "aws_iam_role_policy" "gateway_youtube" {
  name = "study-planner-gateway-youtube"
  role = aws_iam_role.gateway.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        # The workload access token is already allowed by gateway_github (5b); this adds the key.
        Sid    = "YouTubeKeyOnly"
        Effect = "Allow"
        Action = ["bedrock-agentcore:GetResourceApiKey"]
        Resource = [
          aws_bedrockagentcore_api_key_credential_provider.youtube.credential_provider_arn,
          aws_bedrockagentcore_gateway.tools.workload_identity_details[0].workload_identity_arn,
          "arn:aws:bedrock-agentcore:${var.region}:${local.account_id}:workload-identity-directory/default",
          "arn:aws:bedrock-agentcore:${var.region}:${local.account_id}:token-vault/default",
        ]
      },
      {
        Sid      = "YouTubeSecretOnly"
        Effect   = "Allow"
        Action   = ["secretsmanager:GetSecretValue"]
        Resource = aws_bedrockagentcore_api_key_credential_provider.youtube.api_key_secret_arn[0].secret_arn
      }
    ]
  })
}
