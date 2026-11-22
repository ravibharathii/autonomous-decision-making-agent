# Slice 5d implementation evidence

## Step 0: native structured output on the catalog (2026-11-22)

`uv run python scripts/model_probe.py --native`, using the focus schema (an enum of 4 values).

| Model | Native | First call | Picked for "learn AgentCore Gateway" |
| --- | --- | --- | --- |
| Claude Haiku 4.5 | yes | 1.4 s | `agentcore-gateway` |
| Mistral Large 3 | yes | 4.4 s | `agentcore-gateway` |
| Kimi K2.5 | yes | 2.6 s | `agentcore-gateway` |
| DeepSeek v3.2 | yes | 3.4 s | `agentcore-gateway` |
| Qwen3 235B | yes | 0.8 s | `agentcore-gateway` |
| Nova 2 Lite | no: "This model doesn't support the outputConfig field" | — | — |
| gpt-oss-120b | no: it accepted the field but returned no JSON text | — | — |

The documented "up to about 90 s" grammar compile did not appear for this small schema, so no
warm-up was built *(D4)*.

## The build, test-first

| Layer | Files |
| --- | --- |
| Curriculum | `curricula.py`: four AWS branch topics; display titles for every topic; the first five are unchanged |
| Path | `planner.py`: `path_topic_ids` (focus plus prerequisites, transitively, in curriculum order), `plan_topics` (the snapshot), `topics_of` (derived for older plans) |
| Focus | `focus.py`: `ConverseFocusPicker` (outputConfig `json_schema`, enum), `StrandsFocusPicker`, `KeywordFocusPicker`, and `pick_focus` (15 s, checks, labelled fallbacks); prompt `focus_picker_v1` |
| Catalog | `native_structured_output` per model; `AgentFactory` builds the matching picker |
| Domain and storage | `PlanTopic`, `FocusMetadata`, `WhatChanged.topics_added` and `topics_removed`; stored per version |
| Rules | Next activity and the study log read the plan's snapshot (prerequisites limited to the plan) |
| Revision | A new goal re-picks; done topics are frozen; the new path is added; topics not done and off the path are dropped |
| API | `focus`, `topics` and `subject_topic_count` on plans; the focus tokens count in the plan's cost |
| UI | `focus.tsx` (`FocusLine`, `topicTitle`); "What changed" lists added and removed topics |
| Course material | Three curated documents (Memory, Identity, Observability), ingested into the Knowledge Base: 3 indexed, 0 failed |

### Acceptance criteria and their proof

| AC | Proof |
| --- | --- |
| AC-01 | `tests/domain/test_goal_path.py` (branches, the first five unchanged, titles, validity of both curricula); documents ingested |
| AC-02 | `tests/domain/test_focus.py` (18 tests); the provider tests; cloud: 7 native and 4 Strands picks, 0 fallbacks |
| AC-03 | Path tests; Azure's branching prerequisites; the contract test of the Gateway path |
| AC-04 | `tests/integration/test_goal_plans_repository.py`; the older-plan contract test |
| AC-05 | Revision domain tests and contract tests; next activity on the Memory path |
| AC-06 | `tests/focus.test.tsx`; the page test; the browser journey |
| AC-07 | The `focus.pick` span (topic, method, source, model, fallback reason, path size, reason as content); no new IAM; least privilege unchanged |
| AC-08 | `verify-slice-05d.sh`; `e2e/goal-shaped-plan.spec.ts`; `cloud-goal-check.sh` |

### Commands and results

- **`./scripts/verify-slice-05d.sh`:** exit 0.
  - Checkov: 93 passed and 0 failed.
  - Backend: **623 tests, 100%**.
  - Frontend: **140 tests, 100%** on all four measures.
  - Browser: **18 Chromium tests**.
  - The Langfuse trace check passed.
- **`./scripts/seed-course-material.sh`:** 3 documents registered; ingestion `HR4TTI96IE` is
  COMPLETE (11 scanned, 3 indexed).
- **`./scripts/cloud-goal-check.sh`** (180 minutes a week, 4 weeks):

| Model | Goal | Focus | Method | Topics | Cited | Request | Cost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Haiku 4.5 | Learn AgentCore Gateway | Gateway | native | 5 | 5 | 8 s | $0.0136 |
| Haiku 4.5 | Secure the API keys my agent uses… | Identity | native | 6 | 6 | 10 s | $0.0206 |
| Haiku 4.5 | Remember each user's preferences… | Memory | native | 4 | 4 | 8 s | $0.0146 |
| Haiku 4.5 | Deploy my agent to production | **Gateway** (poor: Runtime fits) | native | 5 | 5 | 10 s | $0.0205 |
| Haiku 4.5 | Learn everything about AgentCore | whole subject | native | 9 | 0 (explainer `turn_limit`) | 15 s | — |
| Nova 2 Lite | Learn AgentCore Gateway | Gateway | strands | 5 | 5 | 8 s | $0.0046 |
| Nova 2 Lite | Remember each user's preferences… | Memory | strands | 4 | 4 | 6 s | $0.0041 |
| gpt-oss-120b | Learn AgentCore Gateway | Gateway | strands | 5 | 0 (explainer `turn_limit`) | 3 s | — |
| gpt-oss-120b | Remember each user's preferences… | Memory | strands | 4 | 4 | 7 s | $0.0024 |
| Qwen3 235B | Learn AgentCore Gateway | Gateway | native | 5 | 5 | 12 s | $0.0031 |
| Qwen3 235B | Secure the API keys my agent uses… | Identity | native | 6 | 6 | 18 s | $0.0046 |

### Findings

1. **Structured output works on both paths.** The enum and the code check held for 11 of 11
   picks; nothing fell back.
2. **A valid but poor focus.** For "Deploy my agent to production", Haiku chose Gateway, with
   the reason "Gateway covers deployment". That is wrong: Runtime deploys agents. The enum
   prevents invented topics, not bad judgement. The reason is visible and the goal can be
   revised; evaluation belongs to Slice 6.
3. **The reasons are model text.** Haiku described Gateway as "the core routing and request
   management component", which is inaccurate. Reasons are shown as the model's words, not as
   facts.
4. **The 9-topic whole-subject plan hit the explainer's turn limit (owner decision).** The
   Slice 3c limits (4 turns, 3 searches) are too tight for 9 topics, so the plan fell back to the
   labelled baseline. Goal shaping makes 9-topic plans rarer, but the limit is an owner
   decision.
5. **No first-request delay this time.** The first plan of the process took 8 s. The Slice 5c
   open issue remains open.

### Defects found and fixed

- **Next activity broke on a cut-down plan.** Rules saw a prerequisite that was outside the
  plan. Prerequisites are now limited to the plan's own topics, as before.
- **Old tests encoded the 5-topic whole subject.** They now use goals that name Runtime (the
  original 5-topic chain) or the new real counts.
- **Display titles changed two labels in tests:** "Tools and MCP" and "AgentCore Runtime".
- **The API wiring script stopped once** on a stale pattern and wrote nothing; it was reapplied
  whole.

### Known limitations

- **No learner override of the focus** *(D5)*.
- **One focus per plan.**
- **Revision cost:** the focus tokens of a revision count in that revision's cost.
- **Fallback plans** have no cost (the Slice 5c limitation).
