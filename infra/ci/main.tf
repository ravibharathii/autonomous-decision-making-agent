# Slice 7b (D4, D5): the pipeline's two AWS roles, applied only by the owner from their machine,
# never by CI (the roles' guard policy also denies CI any change to them).
#   study-planner-ci-plan    pull requests and main: read the state and the managed resources;
#   study-planner-ci-deploy  jobs in the GitHub environment "dev": plan, apply, deploy-check.
# The trust (exact `sub` values) and the guard come from the shared ci-templates module; this
# file says what each role may do. Both are denied learner data: plan items, memory, vectors,
# documents, secrets and API keys.
#
#   make ci-roles   (init with backend.hcl, plan, then apply after review)
terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.0, < 7.0"
    }
  }
  # Partial configuration: bucket and region come from ../baseline/backend.hcl.
  backend "s3" {
    key          = "ci/terraform.tfstate"
    encrypt      = true
    use_lockfile = true
  }
}

variable "region" {
  type    = string
  default = "us-east-2"
}

variable "github_repository" {
  type    = string
  default = "ravibharathii/autonomous-decision-making-agent"
}

# The repository uses immutable subjects (owner and repository IDs in the token's sub), from
# `gh api repos/<owner>/<repo>/actions/oidc/customization/sub`. A re-created repository with the
# same name gets new IDs, so it cannot assume these roles.
variable "github_subject_prefix" {
  type    = string
  default = "repo:ravibharathii@1904150/autonomous-decision-making-agent@1458791202"
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { project = "study-planner", slice = "7b", managed = "terraform" }
  }
}

data "aws_caller_identity" "current" {}

locals {
  account = data.aws_caller_identity.current.account_id
  region  = var.region
  # Created once per account by ci-templates/infra/aws-account; its ARN is fixed by the URL.
  oidc_provider_arn = "arn:aws:iam::${local.account}:oidc-provider/token.actions.githubusercontent.com"
  # Resources whose ARNs carry a name we choose.
  buckets      = "arn:aws:s3:::study-planner-*"
  state_bucket = "arn:aws:s3:::study-planner-tfstate-${local.account}-${local.region}"
  artifacts    = "arn:aws:s3:::study-planner-artifacts-${local.account}-${local.region}"
  table        = "arn:aws:dynamodb:${local.region}:${local.account}:table/study-planner"
  functions    = "arn:aws:lambda:${local.region}:${local.account}:function:study-planner-*"
  roles        = "arn:aws:iam::${local.account}:role/study-planner-*"
  # Resources with generated IDs (guardrail, knowledge base, gateway, memory, runtime,
  # credential providers): limited to this account and region.
  bedrock   = "arn:aws:bedrock:${local.region}:${local.account}:*"
  agentcore = "arn:aws:bedrock-agentcore:${local.region}:${local.account}:*"

  # The managed resources' configuration, read by every plan (refresh).
  read_statements = [
    {
      Sid    = "ReadConfiguration"
      Effect = "Allow"
      Action = [
        "dynamodb:Describe*", "dynamodb:List*",
        "s3:GetBucket*", "s3:GetAccelerateConfiguration", "s3:GetEncryptionConfiguration",
        "s3:GetLifecycleConfiguration", "s3:GetReplicationConfiguration", "s3:ListAllMyBuckets",
        "s3vectors:GetVectorBucket", "s3vectors:GetVectorBucketPolicy", "s3vectors:GetIndex",
        "s3vectors:ListVectorBuckets", "s3vectors:ListIndexes", "s3vectors:ListTagsForResource",
        "lambda:Get*", "lambda:List*",
        "iam:Get*", "iam:List*",
        "logs:Describe*", "logs:ListTagsForResource", "logs:ListTagsLogGroup",
        "bedrock:Get*", "bedrock:List*",
        "bedrock-agentcore:Get*", "bedrock-agentcore:List*",
        "budgets:ViewBudget", "budgets:ListTagsForResource",
        "xray:Get*", "xray:List*",
        "sts:GetCallerIdentity",
      ]
      Resource = "*"
    },
    {
      # HeadBucket needs s3:ListBucket. Without it the provider reads a 403 as "the bucket is
      # gone" and plans to create it again (found by the first CI plan). Object names only;
      # objects outside the state and artifacts buckets stay unreadable.
      Sid      = "BucketsExist"
      Effect   = "Allow"
      Action   = ["s3:ListBucket"]
      Resource = "arn:aws:s3:::study-planner-*"
    },
    {
      Sid      = "ReadStateAndArtifacts"
      Effect   = "Allow"
      Action   = ["s3:GetObject", "s3:GetObjectVersion", "s3:GetObjectTagging", "s3:ListBucket", "s3:ListBucketVersions"]
      Resource = [local.state_bucket, "${local.state_bucket}/*", local.artifacts, "${local.artifacts}/*"]
    },
  ]

  # Learner data and secrets, denied whatever else is allowed.
  no_data_statement = {
    Sid    = "NoLearnerDataOrSecrets"
    Effect = "Deny"
    Action = [
      "dynamodb:GetItem", "dynamodb:BatchGetItem", "dynamodb:Query", "dynamodb:Scan",
      "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:DeleteItem", "dynamodb:BatchWriteItem",
      "dynamodb:PartiQL*", "dynamodb:ExportTableToPointInTime",
      "bedrock-agentcore:GetEvent", "bedrock-agentcore:ListEvents", "bedrock-agentcore:CreateEvent",
      "bedrock-agentcore:DeleteEvent", "bedrock-agentcore:GetMemoryRecord",
      "bedrock-agentcore:ListMemoryRecords", "bedrock-agentcore:RetrieveMemoryRecords",
      "bedrock-agentcore:DeleteMemoryRecord", "bedrock-agentcore:ListActors",
      "bedrock-agentcore:ListSessions", "bedrock-agentcore:GetResourceApiKey",
      "bedrock-agentcore:GetResourceOauth2Token", "bedrock-agentcore:GetWorkloadAccessToken*",
      "s3vectors:GetVectors", "s3vectors:ListVectors", "s3vectors:QueryVectors",
      "s3vectors:PutVectors", "s3vectors:DeleteVectors",
      "secretsmanager:GetSecretValue",
      "bedrock:Retrieve", "bedrock:RetrieveAndGenerate",
    ]
    Resource = "*"
  }

  plan_policy = {
    Version   = "2012-10-17"
    Statement = concat(local.read_statements, [local.no_data_statement])
  }

  deploy_policy = {
    Version = "2012-10-17"
    Statement = concat(local.read_statements, [
      local.no_data_statement,
      {
        Sid      = "StateLockAndArtifacts"
        Effect   = "Allow"
        Action   = ["s3:PutObject", "s3:DeleteObject", "s3:PutObjectTagging"]
        Resource = ["${local.state_bucket}/*", "${local.artifacts}/*"]
      },
      {
        Sid    = "Buckets"
        Effect = "Allow"
        Action = [
          "s3:CreateBucket", "s3:PutBucket*", "s3:DeleteBucket*",
          "s3:PutEncryptionConfiguration", "s3:PutLifecycleConfiguration",
          "s3:PutAccelerateConfiguration",
        ]
        Resource = local.buckets
      },
      {
        Sid    = "VectorStore"
        Effect = "Allow"
        Action = [
          "s3vectors:CreateVectorBucket", "s3vectors:DeleteVectorBucket", "s3vectors:CreateIndex",
          "s3vectors:DeleteIndex", "s3vectors:PutVectorBucketPolicy",
          "s3vectors:DeleteVectorBucketPolicy", "s3vectors:TagResource", "s3vectors:UntagResource",
        ]
        Resource = "arn:aws:s3vectors:${local.region}:${local.account}:bucket/study-planner-*"
      },
      {
        Sid    = "PlanTable"
        Effect = "Allow"
        Action = [
          "dynamodb:CreateTable", "dynamodb:DeleteTable", "dynamodb:UpdateTable",
          "dynamodb:UpdateTimeToLive", "dynamodb:UpdateContinuousBackups",
          "dynamodb:TagResource", "dynamodb:UntagResource",
        ]
        Resource = [local.table, "${local.table}/index/*"]
      },
      {
        Sid    = "Functions"
        Effect = "Allow"
        Action = [
          "lambda:CreateFunction", "lambda:DeleteFunction", "lambda:UpdateFunctionCode",
          "lambda:UpdateFunctionConfiguration", "lambda:PublishVersion",
          "lambda:CreateFunctionUrlConfig", "lambda:UpdateFunctionUrlConfig",
          "lambda:DeleteFunctionUrlConfig", "lambda:AddPermission", "lambda:RemovePermission",
          "lambda:TagResource", "lambda:UntagResource",
          "lambda:InvokeFunctionUrl", # deploy-check signs its requests like the proxy
        ]
        Resource = local.functions
      },
      {
        # A role that may create functions could otherwise open one to the internet.
        Sid      = "NoPublicFunctionUrls"
        Effect   = "Deny"
        Action   = ["lambda:CreateFunctionUrlConfig", "lambda:UpdateFunctionUrlConfig"]
        Resource = "*"
        Condition = {
          StringNotEquals = { "lambda:FunctionUrlAuthType" = "AWS_IAM" }
        }
      },
      {
        Sid      = "WebAdapterLayer" # published by AWS in its own account
        Effect   = "Allow"
        Action   = ["lambda:GetLayerVersion"]
        Resource = "arn:aws:lambda:${local.region}:753240598075:layer:LambdaAdapterLayerArm64:*"
      },
      {
        Sid    = "ProjectRoles" # the CI roles themselves are denied by the guard policy
        Effect = "Allow"
        Action = [
          "iam:CreateRole", "iam:DeleteRole", "iam:UpdateRole", "iam:UpdateAssumeRolePolicy",
          "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:TagRole", "iam:UntagRole",
        ]
        Resource = local.roles
      },
      {
        Sid      = "PassProjectRolesToTheServicesOnly"
        Effect   = "Allow"
        Action   = ["iam:PassRole"]
        Resource = local.roles
        Condition = {
          StringEquals = {
            "iam:PassedToService" = ["lambda.amazonaws.com", "bedrock.amazonaws.com", "bedrock-agentcore.amazonaws.com"]
          }
        }
      },
      {
        Sid    = "LogGroups"
        Effect = "Allow"
        Action = [
          "logs:CreateLogGroup", "logs:DeleteLogGroup", "logs:PutRetentionPolicy",
          "logs:TagResource", "logs:UntagResource", "logs:TagLogGroup", "logs:UntagLogGroup",
        ]
        Resource = [
          "arn:aws:logs:${local.region}:${local.account}:log-group:/aws/lambda/study-planner-*",
          "arn:aws:logs:${local.region}:${local.account}:log-group:/aws/bedrock-agentcore/*",
          "arn:aws:logs:${local.region}:${local.account}:log-group:/aws/application-signals/data*",
          "arn:aws:logs:${local.region}:${local.account}:log-group:aws/spans*",
        ]
      },
      {
        Sid      = "TraceCheck" # deploy-check finds its trace in aws/spans
        Effect   = "Allow"
        Action   = ["logs:FilterLogEvents"]
        Resource = "arn:aws:logs:${local.region}:${local.account}:log-group:aws/spans:*"
      },
      {
        Sid      = "LogResourcePolicyAndTraces" # these APIs take no resource ARN
        Effect   = "Allow"
        Action   = ["logs:PutResourcePolicy", "logs:DeleteResourcePolicy", "xray:Update*", "xray:Put*"]
        Resource = "*"
      },
      {
        Sid    = "GuardrailAndKnowledgeBase"
        Effect = "Allow"
        Action = [
          "bedrock:CreateGuardrail", "bedrock:UpdateGuardrail", "bedrock:DeleteGuardrail",
          "bedrock:CreateGuardrailVersion", "bedrock:CreateKnowledgeBase",
          "bedrock:UpdateKnowledgeBase", "bedrock:DeleteKnowledgeBase", "bedrock:CreateDataSource",
          "bedrock:UpdateDataSource", "bedrock:DeleteDataSource", "bedrock:TagResource",
          "bedrock:UntagResource",
        ]
        Resource = local.bedrock
      },
      {
        Sid    = "AgentCoreControlPlane"
        Effect = "Allow"
        Action = [
          "bedrock-agentcore:CreateAgentRuntime", "bedrock-agentcore:UpdateAgentRuntime",
          "bedrock-agentcore:DeleteAgentRuntime", "bedrock-agentcore:CreateGateway",
          "bedrock-agentcore:UpdateGateway", "bedrock-agentcore:DeleteGateway",
          "bedrock-agentcore:CreateGatewayTarget", "bedrock-agentcore:UpdateGatewayTarget",
          "bedrock-agentcore:DeleteGatewayTarget", "bedrock-agentcore:SynchronizeGatewayTargets",
          "bedrock-agentcore:CreateMemory", "bedrock-agentcore:UpdateMemory",
          "bedrock-agentcore:DeleteMemory", "bedrock-agentcore:CreateWorkloadIdentity",
          "bedrock-agentcore:UpdateWorkloadIdentity", "bedrock-agentcore:DeleteWorkloadIdentity",
          "bedrock-agentcore:TagResource", "bedrock-agentcore:UntagResource",
        ]
        Resource = local.agentcore
      },
      {
        Sid      = "Budget"
        Effect   = "Allow"
        Action   = ["budgets:ModifyBudget", "budgets:TagResource", "budgets:UntagResource"]
        Resource = "arn:aws:budgets::${local.account}:budget/study-planner-*"
      },
      {
        Sid       = "OnlyThisRegion"
        Effect    = "Deny"
        NotAction = ["iam:*", "budgets:*", "sts:*", "s3:ListAllMyBuckets"]
        Resource  = "*"
        Condition = { StringNotEquals = { "aws:RequestedRegion" = local.region } }
      },
    ])
  }
}

module "ci_roles" {
  # A pinned commit of the shared module, like the workflows.
  source = "git::https://github.com/ravibharathii/ci-templates.git//modules/github-oidc-roles?ref=b3d1699e900fbecee38598818fb9820db7a120c3"

  name_prefix        = "study-planner"
  github_repository  = var.github_repository
  subject_prefix     = var.github_subject_prefix
  oidc_provider_arn  = local.oidc_provider_arn
  deploy_environment = "dev"
  plan_policy_json   = jsonencode(local.plan_policy)
  deploy_policy_json = jsonencode(local.deploy_policy)
}

output "plan_role_arn" {
  value = module.ci_roles.plan_role_arn
}

output "deploy_role_arn" {
  value = module.ci_roles.deploy_role_arn
}
