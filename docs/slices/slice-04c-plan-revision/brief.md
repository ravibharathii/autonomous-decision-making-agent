# Slice 4c brief: plan revision as new immutable versions

- Status: Validated by the owner on 2026-11-22.
- Learning brief: `learning-brief.md`.
- Acceptance criteria: `acceptance-criteria.md` (approved 2026-11-21).
- Evidence: `implementation-evidence.md`.
- Debrief: `learning-debrief.md`, with a step-by-step diagram for each API call.

## Outcome

**Revise this plan** lets the learner change minutes per week, target weeks or the goal, and give a
reason. The result is a **new version**; older versions never change.

- Finished topics are kept exactly as they were. The Slice 3c agent re-plans the rest within the
  new time budget.
- Each new version shows **What changed**, computed by code.
- **Version history** opens older versions read-only.
- Progress, next-activity suggestions and memory all follow the latest version.
- If two revisions start from the same version, one wins. The other gets a `409` and nothing is
  overwritten.

## What the learner can do

| Learner action | API call | What it does |
| --- | --- | --- |
| Opens a plan | `GET /plans/{plan_id}` | Returns the latest version, with `latest_version`, `reason` and `what_changed` |
| Submits **Revise this plan** | `POST /plans/{plan_id}/revisions` | Freezes done topics, re-plans the rest, computes what changed, writes version *n+1* in one conditional transaction, and remembers the reason |
| Opens **Version history** | `GET /plans/{plan_id}/versions` | Lists every version: number, date, reason, constraints and goal |
| Picks an older version | `GET /plans/{plan_id}/versions/{n}` | Returns that version exactly as created, with today's progress, read-only |

## Where the data lives and moves

```mermaid
flowchart LR
    subgraph Browser
        UI["Plan page: Revise this plan, What changed, Version history"]
    end

    subgraph API["FastAPI on your machine"]
        EP["POST /plans/{id}/revisions"]
        FREEZE["Freeze done topics"]
        AGENT["Plan explainer agent, Slice 3c loop"]
        DIFF["What changed: plain code"]
    end

    subgraph AWS
        subgraph DDB["DynamoDB: one item collection per plan"]
            META[("META: version 1 and latest_version")]
            V1[("ACTIVITY#: version 1 activities")]
            VN[("V#000n and V#000n#ACTIVITY#: later versions")]
            PROG[("PROGRESS#topic: shared by every version")]
        end
        KB["Knowledge Base: course material search"]
        HAIKU["Bedrock: Claude Haiku 4.5"]
        MEM[("AgentCore Memory: short-term events")]
    end

    UI -->|"1. expected_version, changes, reason"| EP
    EP -->|"2. one consistent Query of the partition"| DDB
    EP -->|"3. keep done topics as they are"| FREEZE
    FREEZE -->|"4. remaining topics, new budget, reason"| AGENT
    AGENT <-->|"5. model turns"| HAIKU
    AGENT -->|"6. search"| KB
    AGENT -->|"7. explanations and minutes, or labelled baseline"| DIFF
    DIFF -->|"8. put V#000n items"| VN
    DIFF -->|"8. move pointer only if still expected_version"| META
    EP -->|"9. remember the revision"| MEM
    EP -->|"10. version n with what changed"| UI
```

Step 8 is **one** `TransactWriteItems` call: either the new version and the moved pointer are
both written, or nothing is.

## Measured in AWS (2026-11-22)

- **Revision 1:** minutes per week 300 → 120, with the reason "focus on what I need to deploy".
  Agent Fundamentals was frozen. The four remaining topics sum to exactly 960 min.
- **Revision 2:** the goal changed. History shows versions 1, 2 and 3, and version 1 is
  byte-for-byte unchanged.
- **Stale request:** returned `409` from the API's version check.
- **Two concurrent revisions from version 3:** one `201`, one `409`. The loser's trace shows
  `DynamoDB.TransactWriteItems` → `TransactionCanceledException`.
- **Cost:** about $0.012 per revision.

## How to run

```bash
./scripts/run-app.sh                 # fake explainer, DynamoDB Local, $0
./scripts/run-app.sh --cloud         # Haiku explainer, AWS table
./scripts/verify-slice-04c.sh        # offline gates
./scripts/verify-least-privilege.sh  # AWS: UpdateItem on the plan table only
```
