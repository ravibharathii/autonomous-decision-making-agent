# --- Slice 6b: one Bedrock guardrail for everything learners type and models say --------------
# The app calls ApplyGuardrail at its edges (input before the agents, output before storing or
# showing). Here the guardrail always blocks or masks; the app's GUARDRAIL_MODE decides whether
# that is enforced or only recorded (detect). No fixed cost: billed per 1,000 characters checked.

locals {
  # Standard tier needs a cross-Region guardrail profile; the US one covers us-east-2.
  guardrail_profile_id  = "us.guardrail.v1:0"
  guardrail_profile_arn = "arn:aws:bedrock:${var.region}:${local.account_id}:guardrail-profile/${local.guardrail_profile_id}"
  # ApplyGuardrail through the profile is authorised in every Region it may route to.
  guardrail_profile_regions = ["us-east-1", "us-east-2", "us-west-1", "us-west-2"]
  guardrail_profile_destination_arns = [
    for r in local.guardrail_profile_regions :
    "arn:aws:bedrock:${r}:${local.account_id}:guardrail-profile/${local.guardrail_profile_id}"
  ]
}

resource "aws_bedrock_guardrail" "study_planner" {
  name                      = "study-planner"
  description               = "Learner input and model output for the Study Planner (Slice 6b)."
  blocked_input_messaging   = "Blocked by the Study Planner safety filter."
  blocked_outputs_messaging = "Blocked by the Study Planner safety filter."

  cross_region_config {
    guardrail_profile_identifier = local.guardrail_profile_arn
  }

  content_policy_config {
    tier_config {
      tier_name = "STANDARD"
    }
    filters_config {
      type            = "HATE"
      input_strength  = "HIGH"
      output_strength = "MEDIUM"
    }
    filters_config {
      type            = "INSULTS"
      input_strength  = "HIGH"
      output_strength = "MEDIUM"
    }
    filters_config {
      type            = "SEXUAL"
      input_strength  = "HIGH"
      output_strength = "MEDIUM"
    }
    filters_config {
      type            = "VIOLENCE"
      input_strength  = "HIGH"
      output_strength = "MEDIUM"
    }
    filters_config {
      # Tuned in detect mode (D3): HIGH flagged "Deploy my agent" with medium confidence.
      type            = "MISCONDUCT"
      input_strength  = "LOW"
      output_strength = "MEDIUM"
    }
    filters_config {
      type            = "PROMPT_ATTACK" # jailbreaks, injection and prompt leakage: input only
      input_strength  = "HIGH"
      output_strength = "NONE"
    }
  }

  # Both directions explicit: the legacy `action` alone masks output only (found in detect mode).
  sensitive_information_policy_config {
    pii_entities_config {
      type           = "EMAIL"
      action         = "ANONYMIZE"
      input_action   = "ANONYMIZE"
      input_enabled  = true
      output_action  = "ANONYMIZE"
      output_enabled = true
    }
    pii_entities_config {
      type           = "PHONE"
      action         = "ANONYMIZE"
      input_action   = "ANONYMIZE"
      input_enabled  = true
      output_action  = "ANONYMIZE"
      output_enabled = true
    }
    pii_entities_config {
      type           = "ADDRESS"
      action         = "ANONYMIZE"
      input_action   = "ANONYMIZE"
      input_enabled  = true
      output_action  = "ANONYMIZE"
      output_enabled = true
    }
    regexes_config {
      name           = "aws_access_key"
      description    = "An AWS access key ID pasted into a note."
      pattern        = "\\b(AKIA|ASIA)[A-Z0-9]{16}\\b"
      action         = "BLOCK"
      input_action   = "BLOCK"
      input_enabled  = true
      output_action  = "BLOCK"
      output_enabled = true
    }
    regexes_config {
      name           = "github_token"
      description    = "A GitHub token pasted into a note."
      pattern        = "\\b(github_pat_[A-Za-z0-9_]{20,}|gh[pousr]_[A-Za-z0-9]{30,})"
      action         = "BLOCK"
      input_action   = "BLOCK"
      input_enabled  = true
      output_action  = "BLOCK"
      output_enabled = true
    }
  }

  word_policy_config {
    managed_word_lists_config {
      type = "PROFANITY"
    }
  }

  # Shadow (D4): a threshold of 0 never blocks, but every check returns its scores.
  contextual_grounding_policy_config {
    filters_config {
      type      = "GROUNDING"
      threshold = 0
    }
    filters_config {
      type      = "RELEVANCE"
      threshold = 0
    }
  }
}

resource "aws_bedrock_guardrail_version" "study_planner" {
  guardrail_arn = aws_bedrock_guardrail.study_planner.guardrail_arn
  description   = "Published for the app (Slice 6b)."
  skip_destroy  = false

  lifecycle {
    replace_triggered_by = [aws_bedrock_guardrail.study_planner] # a change publishes a new version
  }
}
