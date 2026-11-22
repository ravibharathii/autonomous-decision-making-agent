# Slice 4a learning debrief: a learner's plans and progress

## 1. What was built

```text
Browser: learnerId (UUID in localStorage) -> X-Learner-Id on create, list, progress
API  POST /plans        -> plan item + learner_id, created_at, GSI1PK, GSI1SK (only on the plan item)
     GET  /plans        -> Query IndexName=plans-by-learner, ScanIndexForward=false, Limit=20
                           -> plans + next_cursor (LastEvaluatedKey, checked on the way back)
     PUT  /plans/{id}/progress/{topic}
                        -> read plan (owner? topic in plan?) -> TransactWriteItems:
                           ConditionCheck META learner_id = caller + Put PROGRESS#<topic>
     GET  /plans/{id}   -> one Query of the plan partition: META, ACTIVITY#…, PROGRESS#…
```

## 2. Features and how they behaved

- **The GSI.** One `global_secondary_index` block in Terraform; the app writes the index keys only
  on plan items, so activities and progress never enter it (tested). Projection `INCLUDE` keeps just
  the five list fields.
- **Changing a live table.** The plan showed an in-place update, as expected. The apply took 8 min
  26 s on a table with a handful of items: DynamoDB builds every new index in the background and
  Terraform waits for it to become `ACTIVE`.
- **Eventual consistency.** In the cloud run the new plan was listed on the first request; the UI
  still adds a just-created plan itself, so a lagging index would not show.
- **Pagination.** `LastEvaluatedKey` becomes an opaque cursor. On the way back the server accepts it
  only if it has exactly the index key fields and the caller's own `LEARNER#` partition, so a
  cursor cannot be used to page through another learner's plans.
- **Conditions.** Progress for another learner's plan fails twice over: the API compares owners,
  and the transaction's condition check would refuse it anyway (the 404 trace has no write span).
- **Least privilege.** The app can Query the index but not Scan the table; the admin role can do
  neither.

## 3. Walkthrough

1. DynamoDB console → `study-planner` → **Indexes**: `plans-by-learner`, *Active*, projection
   *Include* (5 attributes). **Explore items** → Query the index with `GSI1PK = LEARNER#<id>`.
2. IAM → role `study-planner-app` → statement `QueryPlanTableIndexesOnly`.
3. Langfuse, trace `348cc6d2d2a2ca12d4555ffb3d3e0209`: `GET /plans` (with `learner.id`) →
   `DynamoDB.Query` with `aws.dynamodb.index_name = plans-by-learner`.
4. Trace `d84850fd2d379ba8a950cedc982666ff`: `PUT …/progress/…` → `DynamoDB.Query` →
   `DynamoDB.TransactWriteItems`.

## 4. Measured

| Item | Result |
| --- | --- |
| GSI creation (apply) | 8 min 26 s; 0 added, 2 changed, 0 destroyed |
| Least privilege | 16/16 checks pass |
| Cloud journey | create (one Haiku plan, about $0.012), list, progress 200, other learner 404 |
| DynamoDB cost | fractions of a cent (one small index write per plan; one Query per list page) |
| Offline gates | 248 backend, 69 frontend tests at 100%, 9 browser tests |

## 5. What changes in production

- Real sign-in (Slice 8): the learner ID would come from a verified token, not the browser.
- Deleting a learner's data: plans, progress and their index entries.
- Budget for the index's write cost on every plan write when volumes grow, and watch for index
  write throttling.

## 6. Check your understanding

1. Why could the learner ID not simply be the sort key of the plan item?
2. What makes the index *sparse*, and why does that matter for cost?
3. Why does the server inspect the cursor it gets back instead of passing it straight to DynamoDB?
4. Progress is keyed by topic, not by activity number. What does that buy Slice 4c?
5. The other learner's progress request got `404` and no write span. Which two checks stopped it?

## 7. Hands-on exercise

In the DynamoDB console, Query `plans-by-learner` for your browser's learner ID (it is in the
browser's `localStorage` as `learnerId`). Then run a **Scan** of the table and compare the *items
scanned* and consumed capacity with the Query's.

## 8. What Slice 4b builds on

The agent will read a learner's recorded progress (per topic, from DynamoDB, the system of record)
through a bounded tool, and AgentCore Memory will hold what it learns about the learner between
sessions.
