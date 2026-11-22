# Slice 4b acceptance criteria (approved by the owner on 2026-11-21, defaults accepted)

## AC-01: One next activity

`POST /plans/{plan_id}/next-activity` requires a valid `X-Learner-Id` header and returns `400`
without one. It returns `404` when the plan does not exist or is not the caller's. On success it
returns exactly one activity: `topic_id`, `title`, `reason` (at most 300 characters),
`source` (`agent` or `fallback`), `fallback_reason` (when `source` is `fallback`), and
`memory_records_used`. When every topic is *done*, it returns `plan_complete: true` without
calling the model.

## AC-02: The choice obeys the rules

A suggestion is accepted only if its topic is in the plan, is not *done*, has every prerequisite
*done*, and its suggested minutes fit `weekly_minutes`. Otherwise, or on a model error or loop
limit, the response is the first eligible topic in plan order, with `source: fallback` and a
reason from `rule_violation`, `turn_limit`, `model_error` or `no_choice`. The agent has one
read-only tool, `get_plan_progress`, with the plan and learner fixed by the server. It may take at
most 3 model turns and 2 tool calls.

## AC-03: Reactions are remembered

`POST /plans/{plan_id}/next-activity/feedback` takes a `topic_id`, a `reaction` (`good`,
`too_hard` or `not_now`) and an optional `note` of up to 280 characters. It requires the owner,
returns `422` for invalid input, and records one short-term event (actor = learner,
session = plan). Each suggestion is also recorded as an event.

## AC-04: Long-term memory shapes later suggestions

Before the model call, the learner's long-term records are retrieved from the namespace
`/learners/{actorId}/preferences` (top 5). They are passed to the model as quoted context. A record
written for one learner is never retrieved for another, which is tested with two learners against
the fake and verified once in AWS. In AWS, after a *Too hard* reaction and the extraction delay, a
later suggestion reports `memory_records_used ≥ 1`. The delay is measured and recorded in the
evidence.

## AC-05: Forget me

`DELETE /learner/memory` deletes the caller's long-term records and their events across plans,
and then returns `204`. After that, `memory_records_used` is `0`. The UI offers it as
**Forget what you know about me**, with a confirmation step.

## AC-06: Memory failure does not break suggestions

If retrieval fails or takes more than 2 s, the suggestion is made without memory
(`memory_records_used: 0`). If writing an event fails, the suggestion is still returned. Both cases
set `memory.status` on the span. Nothing is shown to the learner as an error.

## AC-07: UI

An open plan has a **What should I study next?** button. The result shows the activity, the reason,
a label when the result is a fallback, and three reaction buttons with an optional note. The UI
shows a loading state, and a failed request shows an error message. Selecting the suggested
activity scrolls to its row in the plan.

## AC-08: Infrastructure by Terraform, least privilege

Terraform creates an `aws_bedrockagentcore_memory` (30-day events) and an
`aws_bedrockagentcore_memory_strategy` of type `USER_PREFERENCE` with the namespace above. The app
role is allowed the six data-plane actions on that memory ARN only.
`verify-least-privilege.sh` checks that the app may create and retrieve, that the app is denied
`DeleteMemory`, and that the admin is denied `CreateEvent`. The plan passes checkov and the
banned-resource policy, and the idle cost is $0.

## AC-09: Visible in traces, private in logs

Spans exist for `memory.recall`, `memory.remember` and `memory.forget`, the agent turns, the tool
call and `next_activity.rule_check`, with `learner.id`, `source` and `fallback_reason`.
Notes and memory record text may appear in traces, but never in logs. Logs carry `plan_id`,
`topic_id`, `source` and `reaction` only.

## AC-10: Tests and modes

TDD with 100% backend and frontend coverage. No test calls AWS. `--fake` uses a scripted chooser
and an in-process memory. `--local` uses Ollama with the in-process memory. `--cloud` uses Haiku
and AgentCore Memory. `./scripts/verify-slice-04b.sh` runs all offline gates. A browser journey
covers suggest, react, forget.

## Defaults (approved)

- Event expiry: 30 days.
- Strategy: USER_PREFERENCE only.
- Retrieval: top 5 records, 2 s timeout.
- Note: up to 280 characters.
- Loop limits: 3 model turns and 2 tool calls.
- New dependency: `bedrock-agentcore`.
