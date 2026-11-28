# Slice 2 acceptance criteria (approved by the owner on 2026-11-15)

## AC-01: Agent-explained plan

Given a working model provider, when the learner creates a plan, then plan version 1 shows every
activity in the same order as the Slice 1 deterministic planner, each with a non-empty
explanation and a positive number of suggested minutes, and the plan is labelled as agent-generated.

## AC-02: Time budget invariant

Revised by the owner on 2026-11-15 after Haiku 4.5 exceeded the budget. The model returns a
relative weight from 1 to 10 per topic and never calculates minutes. The application turns the
weights into whole minutes, at least 1 per topic and summing exactly to weekly minutes × target
weeks (largest-remainder rounding, ties to the earlier topic). If the budget is smaller than the
number of topics, the model is not called and the labelled baseline is returned with reason
`budget_too_small`. Agent output that changes or reorders topics, or fails the output schema, is
rejected and never shown.

## AC-03: Labelled fallback

When the model call errors, times out, or its output is rejected (AC-02), the system persists and
displays the deterministic baseline plan labelled "Baseline plan — agent unavailable", records a
machine-readable fallback reason, and the learner is not blocked.

## AC-04: Switchable provider

Setting `MODEL_PROVIDER` to `ollama` or `bedrock` (with the matching model setting) selects that
provider without code changes. An unknown or incomplete configuration stops the API at startup
with a clear message. The plan shows which provider and model produced it.

## AC-05: Generation metadata persisted

Each plan stores its source (agent or baseline), provider, model ID, prompt version, latency, token
usage when the provider reports it, and fallback reason, atomically with the plan in DynamoDB. A
refresh returns the same values. Plans created in Slice 1 without metadata still load and display.

## AC-06: Untrusted input boundary

The goal is limited to 500 characters, and longer input is rejected with a validation message. The
goal reaches the model only as delimited data. Explanations are rendered as plain text. Backend
logs contain the correlation ID and generation metadata but never the goal, prompt, or model
output.

## AC-07: Real-provider proof

An opt-in browser test passes against Ollama, and against Bedrock once the owner approves the cost.
It asserts only the schema, the invariants and persistence, not exact wording. The results,
latency and token cost are recorded in the implementation evidence.
