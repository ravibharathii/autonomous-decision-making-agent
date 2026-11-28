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
  # Slice 7b (D7): null in CI, where the key never goes. A write-only key is sent only when
  # its *_version changes, so null leaves the stored key unchanged. Rotation stays local.
  default = null
}

variable "github_token_version" {
  description = "Bump to send a rotated token to AgentCore Identity (the key argument is write-only)."
  type        = number
  default     = 1
}

# --- Slice 5f: free learning resources -----------------------------------------------------------

variable "youtube_api_key" {
  description = "YouTube Data API v3 key, restricted to that API in Google Cloud. From .env.youtube via TF_VAR_youtube_api_key; ephemeral, so it is never written to the plan or state."
  type        = string
  sensitive   = true
  ephemeral   = true
  # Slice 7b (D7): null in CI, where the key never goes. A write-only key is sent only when
  # its *_version changes, so null leaves the stored key unchanged. Rotation stays local.
  default = null
}

variable "youtube_api_key_version" {
  description = "Bump to send a rotated YouTube key to AgentCore Identity (the key argument is write-only)."
  type        = number
  default     = 1
}
