variable "region" {
  description = "Region for the table, traces and the inference profile."
  type        = string
  default     = "us-east-2"
}

variable "budget_email" {
  description = "Email for the monthly budget alert. Supplied in terraform.tfvars, which is git-ignored."
  type        = string
  sensitive   = true
}

variable "budget_limit_usd" {
  description = "Monthly AWS spend that triggers the alert (ADR 0002)."
  type        = number
  default     = 5
}

variable "inference_profile_id" {
  description = "The one Bedrock cross-region inference profile the app may call."
  type        = string
  default     = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
}

variable "foundation_model_id" {
  description = "The foundation model behind the inference profile."
  type        = string
  default     = "anthropic.claude-haiku-4-5-20251001-v1:0"
}

variable "model_regions" {
  description = "Every destination region of the inference profile (aws bedrock get-inference-profile)."
  type        = list(string)
  default     = ["us-east-1", "us-east-2", "us-west-2"]
}

variable "table_name" {
  type    = string
  default = "study-planner"
}

variable "embedding_model_id" {
  description = "Embedding model used by the Knowledge Base (Slice 3b)."
  type        = string
  default     = "amazon.titan-embed-text-v2:0"
}

variable "embedding_dimensions" {
  description = "Vector size; must match the S3 Vectors index and the embedding model setting."
  type        = number
  default     = 1024
}

# --- Slice 5b: the GitHub study log ---------------------------------------------------------------

variable "github_owner" {
  description = "Owner of the sandbox repository for study logs. Supplied in terraform.tfvars, which is git-ignored."
  type        = string
}

variable "github_repo" {
  description = "The one sandbox repository study logs are posted to (private). Supplied in terraform.tfvars."
  type        = string
}

variable "github_token" {
  description = "Fine-grained token for the sandbox repository (Issues read and write). From .env.github via TF_VAR_github_token; ephemeral, so it is never written to the plan or state."
  type        = string
  sensitive   = true
  ephemeral   = true
}

variable "github_token_version" {
  description = "Bump to send a rotated token to AgentCore Identity (the key argument is write-only)."
  type        = number
  default     = 1
}
