# Slice 4c learning brief: plan revision as new immutable versions

- Status: approved by the owner on 2026-11-21, together with the acceptance criteria.
- Builds on:
  - Slice 3c: the plan explainer agent;
  - Slice 4a: progress kept per topic in the plan's partition;
  - Slice 4b: the learner memory.

## 1. What you will be able to do at the end

- **Revise a plan.** Open a plan, click **Revise this plan**, and change one or more of: minutes
  per week, target weeks, the goal, or a reason ("I have less time now", "focus on deployment").
- **Get a new version.** The result is **version 2**, a new version that sits next to version 1;
  version 1 is never changed. Topics you have finished keep their minutes and explanation. The
  agent re-plans only the topics that are left.
- **See what changed.** The new version lists the changes, for example "Minutes per week 300 → 120"
  and "Bedrock Models 91 → 40 min". Code computes this list, not the model.
- **Browse history.** Open any earlier version from a **Version history** list. Your progress,
  the next-activity suggestions and *My plans* all follow the latest version.
- **Explain the mechanics:** how DynamoDB stores versions next to each other in one item
  collection, and how one conditional transaction stops two revisions from overwriting each other.

## 2. Features and concepts

### Immutable versions in one item collection

Version 1 stays exactly where it is today. Each revision adds new items to the same partition
and moves one pointer.

| Item | `PK` | `SK` | Notes |
| --- | --- | --- | --- |
| Plan (version 1, unchanged) | `PLAN#<id>` | `META` | Gains `latest_version` |
| Version 1 activities (unchanged) | `PLAN#<id>` | `ACTIVITY#0001` … | |
| Version *n* (n ≥ 2) | `PLAN#<id>` | `V#0002` | Constraints, reason, generation, what changed |
| Version *n* activities | `PLAN#<id>` | `V#0002#ACTIVITY#0001` … | |
| Progress (unchanged) | `PLAN#<id>` | `PROGRESS#<topic>` | Keyed by topic, so it carries across versions with no copying |

Reading the latest version takes one strongly consistent Query of the partition, as today. The
code then picks the items for `latest_version`. A plan is limited to **20 versions**, which keeps
the partition small (at most about 150 small items).

### Optimistic concurrency with a conditional transaction

A revision request says which version it starts from (`expected_version`). One
`TransactWriteItems` call does three things together:

1. puts `V#000n`, but only if it does not exist yet;
2. puts the version's activity items;
3. updates `META` to set `latest_version = n`, but only if `latest_version` is still
   `expected_version` (`ConditionExpression`).

If someone else revised first, the condition fails, nothing is written, and the API returns
`409 Conflict` with the current version. This is the pattern DynamoDB uses instead of locks.

### Re-planning only what is left

- **Finished topics are frozen.** Topics marked *done* are copied unchanged into the new version.
- **The agent re-plans the rest.** It is the same bounded Slice 3c loop: course material search,
  at most 4 turns, citations validated. It now receives the remaining topics, the new
  constraints and the learner's reason. The reason is passed as untrusted data, and the prompt
  version becomes `plan_explainer_v4`.
- **Time is split across what is left.** The new budget is weekly minutes × weeks, divided only
  over the remaining topics.
- **The fallback still works.** If the agent fails, the version is still created as a labelled
  baseline, the same rule as plan creation.

### "What changed" is computed, not generated

The server compares version *n−1* with version *n*:

- constraints that changed: weekly minutes, target weeks, goal;
- for each topic, minutes before and after;
- which topics were frozen because they were done.

The list is deterministic and tested. The model's explanations say *why*; the code says *what*.

### Memory (from 4b)

The revision reason is also stored as a learner memory event: "I revised my plan: I have less
time now (minutes per week 300 → 120)". The next-activity agent can then learn from it. If memory
fails, the revision still succeeds, the same rule as in 4b.

## 3. Data flow

```mermaid
flowchart LR
    subgraph Browser
        UI["Plan page: Revise this plan, Version history"]
    end

    subgraph API["FastAPI on your machine"]
        EP["POST /plans/{id}/revisions"]
        FREEZE["Freeze done topics"]
        AGENT["Plan explainer agent, Slice 3c loop"]
        DIFF["What changed: plain code"]
    end

    subgraph AWS
        DDB[("DynamoDB: META, versions, activities, progress")]
        KB["Knowledge Base: course material search"]
        HAIKU["Bedrock: Claude Haiku 4.5"]
        MEM[("AgentCore Memory: short-term events")]
    end

    UI -->|"1. expected_version, new constraints, reason"| EP
    EP -->|"2. read latest version and progress"| DDB
    EP -->|"3. keep done topics as they are"| FREEZE
    FREEZE -->|"4. remaining topics, new budget, reason"| AGENT
    AGENT <-->|"5. model turns"| HAIKU
    AGENT -->|"6. search"| KB
    AGENT -->|"7. explanations and minutes, or labelled baseline"| DIFF
    DIFF -->|"8. one conditional transaction: new version items and META.latest_version"| DDB
    EP -->|"9. remember the revision reason"| MEM
    EP -->|"10. version n with what changed"| UI
```

| Learner action | API call | What it does |
| --- | --- | --- |
| Opens a plan | `GET /plans/{plan_id}` (changed) | Returns the **latest** version, with `what_changed` if the version is above 1 |
| Clicks **Revise this plan** and submits | `POST /plans/{plan_id}/revisions` (new) | Creates version *n+1*, or returns `409` if the plan changed meanwhile |
| Opens **Version history** | `GET /plans/{plan_id}/versions` (new) | Lists every version: number, date, reason, constraints |
| Picks an older version | `GET /plans/{plan_id}/versions/{n}` (new) | Returns that version, read-only |

## 4. API flow (draft)

### 4.1 `POST /plans/{plan_id}/revisions`

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant UI as Browser
    participant API as API
    participant DB as DynamoDB
    participant AG as Plan explainer agent
    participant MEM as AgentCore Memory

    L->>UI: Change minutes, weeks or goal, give a reason, submit
    UI->>API: POST revisions: expected_version, changes, reason
    Note over API: No change and no reason, or invalid values: 422
    API->>DB: Read the plan partition, consistent
    Note over API: Not the owner: 404. Every topic done or 20 versions reached: 409
    alt expected_version is not the latest
        API-->>UI: 409 with the current version
        UI-->>L: "This plan changed. Reload to see version n."
    end
    API->>API: Freeze done topics, budget = weekly minutes x weeks
    API->>AG: Remaining topics, new constraints, reason as untrusted data
    AG-->>API: Explanations, weights, citations, or a failure
    API->>API: Allocate minutes over remaining topics, or labelled baseline
    API->>API: Compute what changed against the previous version
    API->>DB: TransactWriteItems: put V#n and its activities, update META only if latest = expected
    alt Another revision won the race
        DB-->>API: TransactionCanceled
        API-->>UI: 409
    else Written
        DB-->>API: OK
        API->>MEM: Remember "I revised my plan: reason (changes)"
        API-->>UI: 201 version n with what_changed
        UI-->>L: Version n and the list of changes
    end
```

### 4.2 `GET /plans/{plan_id}/versions` and `GET /plans/{plan_id}/versions/{n}`

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant UI as Browser
    participant API as API
    participant DB as DynamoDB

    L->>UI: Open "Version history"
    UI->>API: GET /plans/{plan_id}/versions
    API->>DB: Query the plan partition
    API-->>UI: Every version: number, created_at, reason, constraints
    L->>UI: Pick version 1
    UI->>API: GET /plans/{plan_id}/versions/1
    API->>DB: Query the plan partition
    alt That version exists
        API-->>UI: Version 1 with today's progress statuses
        UI-->>L: Read-only view with "Back to the latest version"
    else It does not
        API-->>UI: 404
    end
```

Opening a plan or a version by link works without the learner header, as it did for plans in 4a.
Revising needs the owner.

## 5. Where it sits, and what we leave out

Left out of this slice:

- changing the subject, which means creating a new plan;
- deleting or restoring old versions, because versions are immutable;
- branching versions;
- the agent deciding *on its own* that a plan needs revising. That autonomy belongs with the
  Slice 5 and 6 controls. Here the learner asks.
- updating *My plans*. The list keeps showing the version 1 goal and has no version badge,
  because both would need new fields projected into the `plans-by-learner` index, which means
  another long index rebuild. The opened plan shows its version.

## 6. Alternatives and trade-offs

| Option | For | Against | Proposal |
| --- | --- | --- | --- |
| Versions as items in the plan's partition, with a `latest_version` pointer | One Query reads everything; progress carries over for free; one transaction keeps it consistent | Older versions are read along with the latest (bounded by the 20-version limit) | **Use** |
| A new `plan_id` per version, linked by `parent_plan_id` | Each version is a plain plan | Progress must be copied; My plans fills with versions; links break | No |
| Overwrite the plan and keep history in a separate table or DynamoDB Streams | Reads stay small | The plan is no longer immutable; new resources to manage | No |
| Read the latest version with GetItem on META, then a Query with `begins_with` | Reads only one version's items | Two round trips | Mention in the debrief |
| A model-written summary of "what changed" | Friendlier wording | Can be wrong or invented | No: code computes the changes, and the model's explanations give the reasons |
| Re-plan every topic, including finished ones | Simpler | Overwrites history the learner has earned | No: freeze finished topics |

## 7. Cost (ADR 0002)

| Item | Estimate |
| --- | --- |
| One revision: Haiku plus about one Knowledge Base search | about $0.012 to $0.014, like creating a plan |
| DynamoDB: one transaction of about 7 small items | fractions of a cent |
| Memory event | about $0.00001 |
| New AWS resources | **none**. One IAM action is added: `dynamodb:UpdateItem` on the plan table, needed to move the pointer |
| Cloud check | about 3 revisions plus 1 plan, about $0.06 |

## 8. Security, privacy and failure modes

- **Ownership.** Only the owner can revise. Viewing by link stays open, as before (Slice 8 adds
  sign-in).
- **Untrusted input.** The reason is free text of at most 280 characters. It goes to the model as
  untrusted data and is stored in the version and in memory. It never appears in logs. Traces may
  include it, as ADR 0003 allows.
- **Lost updates** are prevented by the conditional transaction and tested with a deliberate race.
- **Failures.**
  - If the agent fails, the version is still created as a labelled baseline.
  - If memory fails, the revision still succeeds.
  - If DynamoDB fails, nothing is written.

## 9. What to observe while we build

- The DynamoDB console's **Explore items** view of one partition after two revisions: `META`
  with `latest_version: 3`, plus `V#0002…` and `V#0003…`.
- The Langfuse trace of a revision: read the plan, freeze done topics, run the agent turns and
  searches, compute what changed, then `DynamoDB.TransactWriteItems` and `memory.remember`.
- The `409` trace of a lost race, which shows no second write.

## 10. Read first

- [DynamoDB condition expressions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Expressions.ConditionExpressions.html)
- [DynamoDB transactions](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html)
- [Version control with DynamoDB sort keys](https://aws.amazon.com/blogs/database/implementing-version-control-using-amazon-dynamodb/)
