# Slice 4b implementation evidence

- Date: 2026-11-21
- Branch: `slice-03a-aws-baseline-observability`, after the Slice 4a commit `790ca51`.
- The owner approved the acceptance criteria and their defaults on 2026-11-21:
  - events expire after 30 days;
  - USER_PREFERENCE is the only strategy;
  - retrieval returns the top 5 records, with a 2 s timeout;
  - notes are at most 280 characters;
  - the loop allows 3 model turns and 2 tool calls.
- No new dependency. The `bedrock-agentcore` SDK was approved, but AgentCore Memory is called
  through boto3's `bedrock-agentcore` data-plane client (see decision 1 below).
- AWS changes, approved by the owner: one memory, one strategy, and one IAM statement.

## TDD cycles

| Cycle | Scope | Red observed | Green |
| --- | --- | --- | --- |
| 1 | Decision rules: topic states, which topics are eligible, plan complete, rule violations, failure and timeout fallbacks, the `progress.read` and `next_activity.rule_check` spans (AC-01, AC-02) | `ModuleNotFoundError: next_activity` | 18 domain tests |
| 2 | Memory port: in-process adapter; AgentCore adapter against a botocore `Stubber` (events, namespaced retrieval, forget with pagination and batch delete); recall timeout and failure; factory (AC-03 to AC-06) | `ModuleNotFoundError: learner_memory` | 17 unit tests |
| 3 | Strands chooser on a scripted model (tool limit, turn limit, untrusted data in the prompt), the fake chooser, and the provider switch. `LoopLimits` became generic and `run_structured` is shared with the plan explainer | `ModuleNotFoundError: fake_chooser` (the provider tests were written with the code) | 8 + 4 unit tests; the 100 existing agent tests unchanged |
| 4 | API: next activity, feedback, forget me, ownership, memory failure, CORS `DELETE`, traces vs logs (AC-01 to AC-06, AC-09) | 19 errors (`create_app` had no `learner_memory`) | 20 contract tests; 321 backend tests at 100% |
| 5 | Terraform and policy: memory and strategy match the code; IAM is limited to this memory's data plane; policy checks on expiry, execution role and custom strategies (AC-08) | 6 failed | 23 infra tests |
| 6 | API client: suggest, feedback (blank note left out), forget (AC-03, AC-05, AC-07) | 6 failed | 18 tests |
| 7 | Page: button and loading state, result card, fallback and memory labels, plan complete, scroll to the row, reactions, forget with confirmation, reset when another plan is opened (AC-07) | 10 failed | 85 frontend tests at 100% |
| — | Browser journeys: suggest, react, remembered, forget; the rule-break fallback | Not observed separately | 2 new; 11 Chromium in total |

## Final offline verification

`./scripts/verify-slice-04b.sh` exited 0 on 2026-11-21, with no AWS calls and no cost.

- **Infrastructure:** checkov 59 passed, 0 failed, 13 skipped.
- **Backend:** ruff and strict mypy clean; 321 tests at 100% statements and branches.
- **Frontend:** lint and typecheck clean; 0 npm vulnerabilities; 85 tests at 100% on all four measures.
- **Browser:** Chromium 11 passed, 1 skipped (the opt-in real-model test).
- **Traces:** Langfuse received the browser journey's trace.

## AWS change (approved by the owner)

- **`make cloud-plan`:** 2 to add (`aws_bedrockagentcore_memory.learners` and
  `aws_bedrockagentcore_memory_strategy.preferences`), 1 to change in place
  (`aws_iam_role_policy.app`), 0 to destroy. The pay-per-use policy passed.
- **`make cloud-apply`:** finished in 154 s.
  - The memory was created in 2 s.
  - The strategy took **2 min 27 s**, because the memory is updated and returns to `ACTIVE`.
- **`./scripts/verify-least-privilege.sh`:** **20/20 PASS**. The new checks:
  - the app may write an event: allowed;
  - the app may search the memory: allowed;
  - the app may delete a memory resource: denied;
  - the admin may write an event: denied.

## Cloud journey (approved by the owner; Haiku 4.5 and AgentCore Memory)

| Step | Result |
| --- | --- |
| Create a plan, then mark Agent Fundamentals *done* | `201` (agent plan, 6,802 / 938 tokens); progress `200` |
| Suggestion 1 | `agent`: Strands Fundamentals, **104 min**, 2,894 / 293 tokens, 2 model turns, 2.6 s, `memory_records_used: 0` |
| Reaction *Too hard*, note "Too much theory at once. I learn best from short hands-on labs of about 30 minutes." | `{"remembered": true}` |
| Long-term extraction | First record after **64 s** (polled every 15 s): `{"context":"Selecting learning activities or modules","preference":"Prefers short hands-on labs of about 30 minutes rather than theory-heavy content",...}` |
| Suggestion 2 | `agent`: Strands Fundamentals, **30 min**, `memory_records_used: 1`; the reason adds "Start with a 30-minute session focused on hands-on labs to match your learning style." 3,011 / 278 tokens |
| Another learner's new plan | `memory_records_used: 0` |
| Another learner asks about my plan | `404` |
| `DELETE /learner/memory` | `204`; log `records=1 events=3`. Afterwards `list-memory-records` returns 0 and `list-events` returns 0 |
| Suggestion after forgetting | `agent`: Strands Fundamentals, 104 min, `memory_records_used: 0` |

**Cost of the journey:** about $0.045.
- Two Haiku plans: about $0.023.
- Four suggestions, 11,682 / 1,070 tokens: about $0.017.
- Five retrievals: $0.0025.
- Six events: about $0.0001.

**Per suggestion:** about $0.0047, close to the $0.005 estimate.

Langfuse traces:

- **Suggestion with memory, `e60b1fe37386a53e090af9970c4978eb`:**
  - `DynamoDB.Query` reads the plan;
  - `memory.recall` (`records_returned = 1`, the record text) wraps `Bedrock AgentCore.RetrieveMemoryRecords`;
  - `next_activity.suggest` wraps `chooser.call`, then `invoke_agent Strands Agents`, then two Haiku `chat` turns, with `progress.read` / `get_plan_progress` and `ActivityChoice` between them;
  - `next_activity.rule_check` (proposed and accepted `strands-fundamentals`, 30 min);
  - `memory.remember` wraps `Bedrock AgentCore.CreateEvent`;
  - `learner.id` is on the request span.
- **First suggestion:** `b4c956bde20269415ade224fcd0462a3`.
- **Feedback:** `5dfd817c3fc37c9868c59c75a6300d49`.
- **Forget, `c5e4b1c9d5bc5ffa0c81d4743956905f`:** `memory.forget`, then `ListMemoryRecords`, `BatchDeleteMemoryRecords`, `ListSessions`, `ListEvents` and three `DeleteEvent` calls.
- **App log:** `next_activity_suggested`, `next_activity_feedback` and `learner_memory_forgotten` lines only. Neither learner ID nor the note text appears anywhere in the log.

## Acceptance criteria evidence

- **AC-01:**
  - contract tests: `400` without the header; `404` for an unknown plan or another learner's plan; exactly one activity with title, reason, minutes, source and memory count; `plan_complete` with no model call (domain test);
  - cloud run above.
- **AC-02:**
  - domain tests: four kinds of rule violation; turn limit, no choice, model error and timeout fallbacks;
  - chooser tests: one tool, 2 reads, 3 turns;
  - contract tests: `#break-rules` and `#fail-agent`;
  - browser test: the fallback label.
- **AC-03:**
  - contract tests: a `200` reaction stored as one USER event; one ASSISTANT event per suggestion; `422` for a bad reaction, a note over 280 characters or a missing topic; `404` for another learner or a topic not in the plan.
- **AC-04:**
  - contract test: two learners are isolated (fake memory);
  - cloud run: extraction after 64 s, `memory_records_used: 1`, another learner gets 0.
- **AC-05:**
  - contract test (`204`, then 0 records);
  - adapter test: records and events deleted, a failed batch delete raises;
  - page tests: the confirmation;
  - browser journey;
  - cloud run: 0 records and 0 events left.
- **AC-06:**
  - unit tests: recall timeout after 0.05 s, unavailable on error, remember reports failure;
  - contract test: broken memory still gives `source: agent` with `memory_status: unavailable`, and a reaction gives `{"remembered": false}`;
  - forget failure gives `503`.
- **AC-07:** page tests and browser journeys.
- **AC-08:**
  - Terraform plan and apply above;
  - infra tests: namespace, expiry, strategy type, the seven actions on this memory's ARN;
  - policy tests;
  - least privilege 20/20.
- **AC-09:**
  - contract test: span names, `learner.id` on the three request spans, no learner ID, note or reason in logs;
  - Langfuse traces and app log above.
- **AC-10:** the gates above; no test calls AWS; `--fake` and `--local` use the in-process memory.

## Decisions made while building (for the owner's review)

1. **Data-plane client instead of the `bedrock-agentcore` SDK.** boto3 already has every Memory
   call. Calling it directly means no new dependency. Each call appears as its own botocore span
   (`Bedrock AgentCore.CreateEvent` and the others). Tests use the same `Stubber` approach as the
   other AWS adapters, and the stub validates request and response shapes against the service model.
2. **A seventh IAM action, `ListSessions`.** Forgetting has to find every plan session of the
   learner, including any plan not listed in DynamoDB. It is read-only and scoped to this memory.
3. **A fifth fallback reason, `timeout`.** It is used when the chooser exceeds the planner
   time limit, which is the same rule as Slice 3c.
4. **Feedback returns `200 {"remembered": bool}`, not `204`.** When the memory cannot store a
   reaction, the page says so honestly.
5. **What "fits the week" means.** `minutes` is the length of the next study session. The rules
   enforce 1 to `weekly_minutes`. The prompt also asks the model to stay within the topic's
   suggested minutes. The fallback uses the smaller of the two.
6. **Records are JSON.** The built-in USER_PREFERENCE strategy stores each preference as a
   JSON string with `context`, `preference` and `categories`. It is passed to the model as is,
   inside the quoted preferences list.

## Defects found and resolved

1. **Two test modules named `test_next_activity.py`** (domain and contract) stopped pytest
   collection, as in 4a. The domain one is now `test_next_activity_decision.py`.
2. **Stubbed AgentCore responses were rejected** because botocore validates IDs: a record ID
   needs `mem-` and 40 to 50 characters, and an event ID looks like `<millis>#<hex>`. The tests now
   use realistic IDs.
3. **The least-privilege output cut action names at the hyphen** (`bedrock` instead of
   `bedrock-agentcore:...`). The grep pattern now allows hyphens.

## Things learned

- Creating a memory strategy takes about 2.5 minutes, and creating the memory itself takes 2 s.
- Long-term extraction took about a minute (64 s) from the reaction event to a retrievable record.
- AgentCore resource names allow no hyphens (`study_planner_learners`). The service adds a
  10-character suffix to make the ID (`study_planner_learners-…`).
- A preference record is structured JSON, not free text.
