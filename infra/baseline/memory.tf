# --- Slice 4b: AgentCore Memory for the next-activity agent ------------------------------------
# Short-term: one event per suggestion and per reaction (actor = learner ID, session = plan ID),
# kept 30 days. Long-term: the built-in USER_PREFERENCE strategy extracts preference records
# into each learner's own namespace. No execution role: built-in strategies need none and bill
# no model use in this account. Idle cost: $0 (storage is billed per event and per record).
# The namespace must match NAMESPACE_TEMPLATE in backend/src/study_planner_api/learner_memory.py
# (checked by a test).

resource "aws_bedrockagentcore_memory" "learners" {
  name                  = "study_planner_learners"
  description           = "What the next-activity agent learns about each learner (Slice 4b)."
  event_expiry_duration = 30
}

resource "aws_bedrockagentcore_memory_strategy" "preferences" {
  name                = "learner_preferences"
  memory_id           = aws_bedrockagentcore_memory.learners.id
  type                = "USER_PREFERENCE"
  description         = "Study preferences per learner, from suggestions and reactions."
  namespace_templates = ["/learners/{actorId}/preferences"]
}
