# Slice 4c learning debrief: plan revision as new immutable versions

## 1. What was built

`brief.md` shows where the data lives and moves. This section walks through each API call step
by step.

### 1.1 The item collection after three revisions (measured in AWS)

```mermaid
flowchart TB
    subgraph P["Partition PK = PLAN#id"]
        META["META: version 1 fields, latest_version = 4"]
        A1["ACTIVITY#0001 to #0005: version 1, never rewritten"]
        PR["PROGRESS#agent-fundamentals: shared by every version"]
        V2["V#0002 and V#0002#ACTIVITY#0001 to #0005"]
        V3["V#0003 and V#0003#ACTIVITY#0001 to #0005"]
        V4["V#0004 and V#0004#ACTIVITY#0001 to #0005"]
    end
    META -->|"latest_version points to"| V4
```

### 1.2 `POST /plans/{plan_id}/revisions`

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant UI as Browser
    participant API as API
    participant DB as DynamoDB
    participant AG as Plan explainer agent
    participant MEM as AgentCore Memory

    L->>UI: Change minutes, weeks or goal, add a reason, Save new version
    Note over UI: Nothing changed and no reason: the page asks for a change, sends nothing
    UI->>API: POST revisions: expected_version and only the changed fields
    Note over API: Invalid values: 422. No header: 400
    API->>DB: Query the plan partition, consistent
    Note over API: Not the owner: 404. Same values and no reason: 422
    alt expected_version is not the latest
        API-->>UI: 409, current_version
    else 20 versions already
        API-->>UI: 409, version limit
    end
    API->>API: plan.freeze: keep done topics exactly
    Note over API: Every topic done: 409, nothing left to re-plan
    API->>AG: Remaining topics, new budget, reason as untrusted data
    AG-->>API: Explanations, weights, citations, or a failure
    API->>API: Minutes split over remaining topics, or labelled baseline
    API->>API: plan.diff: what changed against the previous version
    API->>DB: TransactWriteItems: update META if latest = expected, put V#n, put V#n#ACTIVITY#
    alt Another revision committed first
        DB-->>API: TransactionCanceledException
        API-->>UI: 409, nothing written
        UI-->>L: "This plan changed." and a Reload button
    else Committed
        DB-->>API: OK
        API->>MEM: Remember "I revised my plan. Reason ... Changes ..."
        Note over API,MEM: A memory failure does not fail the revision
        API-->>UI: 201, version n with what_changed
        UI-->>L: Version n, What changed list
    end
```

### 1.3 `GET /plans/{plan_id}/versions` and `GET /plans/{plan_id}/versions/{n}`

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant UI as Browser
    participant API as API
    participant DB as DynamoDB

    L->>UI: Version history
    UI->>API: GET /plans/{plan_id}/versions
    API->>DB: Query the plan partition
    alt Plan exists
        API-->>UI: Versions 1..n, oldest first
    else Unknown plan
        API-->>UI: 404
    end
    L->>UI: Pick version 1
    alt It is the latest version
        UI-->>L: Leave the read-only view, no request
    else An older version
        UI->>API: GET /plans/{plan_id}/versions/1
        API->>DB: Query the plan partition
        API-->>UI: Version 1 as created, today's progress, latest_version
        UI-->>L: Read-only: no progress controls, no Revise, Back to the latest version
    end
```

### 1.4 Existing calls that now follow the latest version

```mermaid
sequenceDiagram
    autonumber
    participant UI as Browser
    participant API as API
    participant DB as DynamoDB

    UI->>API: GET /plans/{plan_id}
    API->>DB: Query the partition, take META.latest_version
    API-->>UI: The latest version, with latest_version, reason, what_changed
    UI->>API: PUT /plans/{plan_id}/progress/{topic}
    API->>DB: PROGRESS#topic, the same item for every version
    UI->>API: POST /plans/{plan_id}/next-activity
    API->>DB: Read the latest version
    Note over API: The agent sees the latest constraints, for example 120 minutes per week
```

## 2. Features and how they behaved

- **Immutable versions.** A revision only *adds* items and moves one attribute on `META`. In the
  cloud run, version 1 read back identical to the response it was created with.
- **Optimistic concurrency.** The API rejects a stale `expected_version` early, before any model
  call. Two requests that both pass that check race to the transaction, and the `META` condition
  lets only one commit. The loser had already spent a model call; that is the price of not
  locking.
- **Freezing.** Finished topics keep their explanation, minutes and citations. The time budget
  goes only to what is left: 960 min over four topics in the cloud run.
- **The reason shapes the plan.** "Focus on what I need to deploy" gave AgentCore Runtime the
  most minutes (332 of 960).
- **What changed is code.** It is a field-by-field and topic-by-topic comparison, so it can be
  tested and cannot be invented by the model.
- **Memory.** Each revision became an event, such as "I revised my plan. Reason: … Changes:
  minutes per week 300 → 120.", which the 4b preference strategy can learn from.

## 3. Walkthrough

1. DynamoDB console → `study-planner` → **Explore items** → query `PK = PLAN#<id>`: `META`
   (`latest_version`), `ACTIVITY#…`, `PROGRESS#…`, `V#0002…`, `V#0003…`.
2. Langfuse trace `b4b3c9c4bc3c14bc31eaf3f232cd1d0f` (revision 1): `DynamoDB.Query` →
   `plan.revise` → `plan.freeze` → `plan.explain` (agent turns and searches) → `plan.diff` →
   `DynamoDB.TransactWriteItems` → `memory.remember`.
3. Trace `fc9df8e247c7ef2a3673492e2de62980` (lost race): the same path, then
   `DynamoDB.TransactWriteItems` **ERROR** `TransactionCanceledException`, and `plan.revise` →
   409.
4. IAM → `study-planner-app` → `PlanTableOnly` now includes `dynamodb:UpdateItem`.

## 4. Measured

| Item | Result |
| --- | --- |
| Terraform | 1 policy changed in place, applied in under 1 s |
| Least privilege | 22/22, including UpdateItem allowed on our table and denied on another |
| Revision (Haiku) | about 6,900 / 850 tokens, 3 searches, 2 turns, 6.5 s, about $0.012 |
| Concurrent revisions | 1 created, 1 `409`, nothing overwritten |
| Cloud run | about $0.06 (1 plan, 4 revisions, 1 suggestion) |
| Offline gates | 363 backend, 100 frontend tests at 100%, 13 browser tests |

## 5. What changes in production

- **Reading old versions.** Each read loads every version's items. With many versions, read
  `META` with GetItem, then Query `begins_with(SK, "V#000n#")`, or move old versions to colder
  storage.
- **The losing race spends a model call.** For expensive re-plans, a short lease on `META` could
  reserve the version before calling the model. That trades simplicity for cost.
- **My plans shows the version 1 goal.** Projecting `latest_version` and the latest goal into
  the index needs an index rebuild.
- **Real sign-in (Slice 8).** Revising requires the owner, but the owner is still an anonymous
  browser ID.

## 6. Check your understanding

1. Why is version 1 never rewritten, even though `META` holds its fields?
2. Which single condition stops two revisions from both becoming version 4?
3. Why does progress need no copying when a new version is created?
4. The stale request was rejected before any model call, but the race loser was not. Why?
5. Why is "what changed" computed by code instead of asked of the model?

## 7. Hands-on exercise

Open the same plan in two browser tabs. Revise in the first, then in the second, and press
**Reload** when asked. In the DynamoDB console, find the `V#000n` items and the moved
`latest_version`, then open **Version history** and compare version 1 with the latest.

## 8. What comes next

Slice 4 is complete: learner, progress, decision agent with memory, and revisions. Slice 5 brings
AgentCore Gateway: tools exposed over MCP, AgentCore Identity, and human approval for external
actions.
