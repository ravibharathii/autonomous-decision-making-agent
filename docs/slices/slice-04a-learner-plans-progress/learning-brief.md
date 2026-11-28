# Slice 4a learning brief: a learner's plans and progress

- Date: 2026-11-21 (after the Slice 3c validation).
- Owner decision (2026-11-21): the roadmap's Slice 4 is split into 4a (this slice: learner ID,
  plans list, progress), 4b (the next-best-activity decision agent with AgentCore Memory) and 4c
  (plan revision as new immutable versions).
- Builds on Slice 1 (plan persistence in DynamoDB) and Slice 3a (the Terraform-managed table and
  the least-privilege app role).

## 1. What you will be able to do at the end

A learner opens the app and sees **My plans**: every plan they created in this browser, newest
first. They reopen any plan, mark each activity *not started*, *in progress* or *done*, and see a
progress summary. A refresh, or reopening the plan later, shows the same progress. This is the
recorded progress the Slice 4b decision agent will read.

```text
Browser (learner ID in localStorage) --X-Learner-Id--> API
   POST /plans                    -> plan item now carries learner_id and created_at
   GET  /plans                    -> Query on index "plans-by-learner" (newest first, paged)
   GET  /plans/{id}               -> plan + progress (one partition read, as today)
   PUT  /plans/{id}/progress/{topic} -> one progress item per topic, conditional on the owner
```

No model is called in this slice: the Bedrock cost is $0. The AWS learning is DynamoDB data
modelling, which every later slice relies on.

## 2. Features and concepts

### An anonymous learner ID (not authentication)

- The browser creates a random UUID once, keeps it in `localStorage` and sends it on every request
  as `X-Learner-Id`. The server checks only that it is a valid UUID.
- It **identifies, it does not authenticate**: anyone who copies the ID sees that learner's plans.
  That is acceptable for a local, single-user portfolio app before Slice 8, and the UI and docs say
  so. Clearing browser storage loses the list (the plans still exist and still open by link).
- Plans created before this slice have no learner ID, so they do not appear in the list.

### A new access pattern, so a new index (ADR 0001)

ADR 0001 says: define the access pattern first, and add an index only for a demonstrated query.
The new pattern is "the plans of one learner, newest first". Today the table is keyed by plan
(`PK = PLAN#<id>`), so answering it would need a full-table **Scan**, reading every item.

- A **global secondary index (GSI)** is a second copy of selected attributes, keyed differently,
  that DynamoDB keeps up to date for us. Ours:
  - name `plans-by-learner`; partition key `GSI1PK = LEARNER#<learner_id>`; sort key
    `GSI1SK = <created_at ISO time>#<plan_id>`, so a Query with `ScanIndexForward=false` returns
    newest first;
  - only the plan's metadata item gets these attributes, so activities and progress never enter
    the index (a *sparse* index);
  - projection `INCLUDE` of just what the list shows: plan ID, subject, goal, status, created at.
- **Index reads are eventually consistent**: a plan created a moment ago may take a fraction of a
  second to appear. We show a plan right after creating it from the create response, so the
  learner never notices; tests cover it.
- **Pagination**: a Query returns at most a page. DynamoDB gives back `LastEvaluatedKey`; we pass it
  to the browser as an opaque `next_cursor` and accept it back. Page size 20.

### Progress as its own items in the plan's partition

- One item per topic: `PK = PLAN#<id>`, `SK = PROGRESS#<topic_id>`, with `status` and `updated_at`.
  It lives next to the plan, so `GET /plans/{id}` still reads everything with one Query.
- Progress is keyed by **topic**, not by activity sequence, so when 4c creates a revised version of
  the plan, recorded progress carries over to the topics that remain.
- The write is a `PutItem` with a **condition**: the plan exists and belongs to this learner
  (checked with a transaction: `ConditionCheck` on the plan item plus the `Put`). Setting the same
  status twice is harmless (idempotent). Last write wins per topic.
- Plans stay immutable: progress never changes the plan item or its activities.

### Terraform: changing a live table

- Adding a GSI to an existing table is an **in-place update**: no data loss, no downtime. DynamoDB
  builds the index in the background (*backfilling*); with our handful of items it takes seconds to
  minutes. `terraform plan` must show `update in-place`, never `must be replaced`.
- The app role needs `dynamodb:Query` on the index ARN (`table/study-planner/index/*`); it already
  has `PutItem`, `Query` on the table and `ConditionCheckItem`. Nothing else changes.
- DynamoDB Local gets the same index from `scripts/create_local_table.py`, which also adds it to an
  existing local table.

## 3. Where it sits, and what we leave out

- In: learner ID header, plans list with paging, reopen, progress per topic, progress summary,
  traces of every read and write.
- Out (later slices): authentication and real access control (Slice 8); deleting plans or a
  learner's data; minutes actually spent; the decision agent and AgentCore Memory (4b); plan
  revision and versions (4c). ADR 0001 also says AgentCore Memory is never the system of record for
  progress: DynamoDB is.

## 4. Alternatives and trade-offs

| Option | Why not (for now) |
| --- | --- |
| Scan the table and filter by learner | Reads every item every time; cost and latency grow with all learners' data |
| Store the plan list in `localStorage` only | No server truth; 4b's agent could not read it; lost on another browser |
| Learner ID as the sort key of the plan item | A Query needs the exact partition key (`PLAN#<id>`), so finding a learner's plans would still be a Scan |
| A second item per plan, `PK = LEARNER#<id>`, written in the same transaction | Same cost and strongly consistent with no AWS change, but our code keeps the copy in sync; the owner chose the GSI to learn indexes (2026-11-21) |
| Learner ID as the table's partition key | A redesign of the Slice 1 keys and a data migration for one new query |
| A second table for progress | Two tables to secure and trace; progress is always read with its plan |
| Cognito sign-in now | Real identity is Slice 8's subject; it would double this slice |

## 5. Cost (ADR 0002)

On-demand DynamoDB: each plan write also writes one small index entry; each list page is one Query.
At portfolio volume this is far below a cent per month. The index stores only the projected
attributes (a few hundred bytes per plan). No Bedrock calls. The `infracost` idle ceiling of $1 a
month is unchanged.

## 6. Security, privacy and failure modes

- The learner ID is pseudonymous. It goes in traces (ADR 0003 allows content there), never in logs.
- A wrong or missing `X-Learner-Id`: `400` on create, list and progress. Progress on someone else's
  plan or an unknown plan: `404` (we do not reveal that it exists). Unknown topic: `404`. Invalid
  status: `422`. Invalid cursor: `400`.
- Index not yet built, or a throttled Query: the list shows a retryable error; plan creation and
  progress are unaffected.

## 7. What to observe while we build

- `terraform plan`: one `update in-place` on `aws_dynamodb_table.plans` (new GSI) and one on the
  app role policy.
- DynamoDB console → table → **Indexes**: `plans-by-learner` going from *Creating* to *Active*;
  **Explore items** → Query the index with `LEARNER#<id>`.
- Langfuse / CloudWatch: `DynamoDB.Query` spans with `IndexName = plans-by-learner`,
  `DynamoDB.TransactWriteItems` for progress, and the learner ID on the request span.

## 8. Read first

- Global secondary indexes: https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/GSI.html
- Sparse indexes: https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/bp-indexes-general-sparse-indexes.html
- Paginating Query results: https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/Query.Pagination.html
- Condition expressions and transactions: https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/transaction-apis.html
- Terraform `aws_dynamodb_table` (`global_secondary_index`): https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/dynamodb_table
