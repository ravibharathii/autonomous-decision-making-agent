# --- Slice 5c: the models the app may invoke, from the same catalog the API reads --------------
# A model reached through a US inference profile ("us." IDs) needs the profile in this region
# and its foundation model in every region the profile routes to; a base model ID needs only
# its foundation model here. A model outside the catalog stays denied.

locals {
  model_catalog = jsondecode(file("${path.module}/../../backend/src/study_planner_api/model_catalog.json"))

  catalog_model_arns = flatten([
    for m in local.model_catalog.models : concat(
      startswith(m.model_id, "us.") ? ["arn:aws:bedrock:${var.region}:${local.account_id}:inference-profile/${m.model_id}"] : [],
      [for r in m.regions : "arn:aws:bedrock:${r}::foundation-model/${m.foundation_model}"]
    )
  ])
}
