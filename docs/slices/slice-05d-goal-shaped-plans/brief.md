# Slice 5d brief: goal-shaped plans

- **Status:** validated by the owner on 2026-11-22, in the browser, in cloud mode.
- **Documents:**
  - `learning-brief.md` (draft, with the structured-output probe of the 7 catalog models);
  - `acceptance-criteria.md` (draft);
  - `test-plan.md`;
  - `implementation-evidence.md` (the native probe and the build);
  - `learning-debrief.md`, with a sequence diagram for each changed endpoint.

## Problem and user

- **User:** a learner whose goal is narrower than the whole subject.
- **The problem:** "Learn AgentCore Gateway" gets the same five topics as every other goal.
- **Outcome:** the plan covers the curated topic that best matches the goal and its
  prerequisites, in order. The page shows which topic is the focus and why.

## Journey

- **Starts** when the learner submits a goal on the plan form.
- **Ends** when they see **Focus: <topic>**, a reason, and a path of N of M topics. Asking for
  the next activity, or revising the goal, then follows that path.

## Scope

**In scope:**
- **Curriculum:** branches in the AWS curriculum *(D1)*, and topic titles.
- **Choosing the focus:** a focus picker on Bedrock structured outputs *(D2)*, with a
  deterministic picker for `--fake` and `--local` *(D6)*.
- **The path:** a path builder (code).
- **Storage:** topics and focus stored with each version, and derived for older plans.
- **Following the path:** next activity and revisions read the plan's topics; a revision with a
  new goal re-picks *(D3)*.
- **UI:** the focus, its reason and the path size.
- **Course material:** three curated documents for the new topics *(D1)*.

**Out of scope:**
- generated topics (5e);
- a focus chosen by the learner *(D5)*;
- several focus topics;
- the explainer agent moving to structured outputs;
- Guardrails (Slice 6).

## Where the data lives and moves

```mermaid
flowchart LR
    subgraph Browser
        UI["Plan page: Focus, reason, N of M topics"]
    end

    subgraph API["FastAPI on your machine"]
        EP["POST /plans, revisions"]
        PICK["Focus picker: Converse + outputConfig json_schema"]
        PATH["Path builder (code)"]
        EXP["Explainer agent (unchanged)"]
        NA["Next activity"]
    end

    subgraph AWS
        HAIKU["Bedrock: Claude Haiku 4.5"]
        GW["AgentCore Gateway: tools (5a)"]
        DDB[("DynamoDB: version with topics and focus")]
    end

    UI -->|"1. goal"| EP
    EP -->|"2. goal, curated topics"| PICK
    PICK <-->|"3. enum-constrained answer"| HAIKU
    PICK -->|"4. focus, reason"| PATH
    PATH -->|"5. ordered path"| EXP
    EXP <-->|"6. search, updates"| GW
    EP -->|"7. store topics, focus, activities"| DDB
    EP -->|"8. plan"| UI
    NA -->|"9. prerequisites from the plan's topics"| DDB
```

| Learner action | API call | What changes |
| --- | --- | --- |
| Create a plan | `POST /plans` | Focus first, then the path; the response adds `topics` and `focus` |
| Open a plan or a version | `GET /plans/{id}`, `GET …/versions/{n}` | Stored `topics` and `focus`, or derived ones for older plans |
| Revise with a new goal | `POST /plans/{id}/revisions` | New focus; What changed lists added and removed topics |
| Next activity | `POST /plans/{id}/next-activity` | Uses the plan's topics |

## Data ownership and persistence

- **Version items:** each version item (`META` for version 1, `V#000n` after) gains:
  - `topics`: a list of `{topic_id, title, prerequisites}`;
  - `focus`: `{topic_id, reason, source, fallback_reason, provider, model_id, latency_ms,
    input_tokens, output_tokens}`.
- **Who owns them:** the plan's learner, and they live as long as the plan.
- **Curriculum changes:** they never alter a stored version.

## Risks

1. **Grammar compile time on first use** (up to about 90 s). Mitigated by the startup warm-up
   and a 15 s picker timeout with fallback *(D4)*; measured in the spike.
2. **The model picks a valid but poor focus.** It is visible (reason shown), revisable, and
   measured on a few goals in the cloud check; evaluation is Slice 6.
3. **Topics that are not done and are off a new path get dropped on revision.** Accepted, and
   shown in What changed.

## Measured (2026-11-22)

- **Focus picks:** 11 of 11 valid across 4 models (7 native, 4 Strands).
- **Paths:** Gateway gives 5 topics, Identity 6, Memory 4, and "everything" 9.
- **A poor pick:** "Deploy my agent to production" got Gateway on Haiku. It is visible,
  revisable, and will be evaluated in Slice 6.
- **Open item for Slice 6:** 9-topic plans exceed the Slice 3c explainer limits
  (`turn_limit`). The limits are unchanged; the owner has not decided yet.
- **Offline gates:** `./scripts/verify-slice-05d.sh` exit 0 (623 backend and 140 frontend tests
  at 100%, 18 Chromium tests).
