# Slice 1 learning debrief: deterministic baseline

Written retrospectively on 2026-11-15. Slice 1 predates the teaching protocol (AI_HANDOFF.md 4.1).

## 1. What was built

A learner picks a subject, enters a goal and a time budget, and gets an ordered study plan that
survives a page refresh. There is no AI in this slice, on purpose.

```text
Browser (Next.js) --POST /plans--> FastAPI --> planner (topological sort) --> DynamoDB Local
Browser refresh   --GET /plans/{id}--------------------------------------->  same plan back
Browser           --GET /subjects--> curriculum configuration
```

## 2. Functionality mapped to technology

| What the learner sees | Technology | Why it matters |
| --- | --- | --- |
| Subject dropdown with AWS and Azure | `GET /subjects` served from curriculum configuration | The UI never hard-codes subjects; a curriculum is data, not code |
| Validation messages for bad numbers | Pydantic models in FastAPI (`gt=0`, `min_length`) returning HTTP 422 | Invalid input is rejected at the boundary before any logic runs |
| Topics in a sensible order | Kahn's topological-sort algorithm over prerequisites, with checks for duplicates, missing prerequisites and cycles | A deterministic, provably correct order. Later AI output is checked against it |
| Plan survives refresh | Plan ID in browser `localStorage`, plan itself in DynamoDB | The browser holds a pointer; the database is the source of truth |
| "Request reference" on screen | A correlation ID per request, returned in `X-Correlation-ID` and written to logs | One ID connects a UI report to a backend log line without logging personal data |

## 3. DynamoDB concepts used

- **Single-table design.** One table, `study-planner`, holds every entity. Items are grouped by
  partition key `PK = PLAN#<plan_id>`.
- **Sort key as a type and order.** `SK = META` holds the plan's details; `SK = ACTIVITY#0001`,
  `ACTIVITY#0002`, ... hold each topic. Zero-padding makes the sort order match the sequence.
- **Access patterns first** (ADR 0001). Slice 1 needed exactly three: create a plan atomically, read
  a plan by ID, and never overwrite a plan. The key design serves exactly those.
- **Transactions.** `TransactWriteItems` writes META and all activities as one unit: all succeed or
  none do. No half-saved plans.
- **Conditional writes.** `ConditionExpression: attribute_not_exists(PK)` on META makes a duplicate
  create fail with `TransactionCanceledException`, mapped to HTTP 409.
- **Query, not Scan.** Reading a plan is one `Query` on `PK`, with `ConsistentRead=True` so a read
  straight after a write sees it.
- **Numbers come back as `Decimal`.** The repository converts them, keeping DynamoDB types out of
  the domain model.
- **DynamoDB Local.** The real DynamoDB API in a Docker container on port 8001, with a Docker volume
  for persistence. Same SDK calls as AWS, zero cost, no account needed.

## 4. Architecture patterns

- **Ports and adapters.** `PlanRepository` is an interface; `DynamoDBPlanRepository` implements it.
  The API and domain never see DynamoDB attribute names, so tests can swap in a fake.
- **Deterministic before probabilistic.** This baseline is the yardstick for every AI slice. In
  Slice 2 the agent is not allowed to change this topic order.
- **Test pyramid.** Domain unit tests, API contract tests, DynamoDB integration tests against
  DynamoDB Local, React component tests, and Playwright browser tests against the real API and
  database. 100% coverage is a gate, not a goal in itself.

## 5. Relation to AWS Bedrock

None yet, by design. Slice 1 gives later slices a known-correct baseline, a persistence model
DynamoDB will keep in AWS, and a test harness that real model calls can be checked against.

## 6. What changes in production

- DynamoDB Local becomes a managed on-demand table created with Terraform (ADR 0002).
- `localStorage` alone is not identity. Real learners need authentication (Slice 8).
- CORS allows only localhost today; it must list the hosted frontend's domain.

## 7. Check your understanding

1. Why is the plan written with a transaction instead of separate `PutItem` calls?
2. What would happen without `attribute_not_exists(PK)` if the same plan ID were created twice?
3. Why `Query` on `PK` rather than `Scan` with a filter?
4. Why does the frontend store only the plan ID, not the whole plan?
5. Why build a non-AI planner before adding an agent?

## 8. Hands-on exercise

List the raw items for one plan and match each attribute to the code that wrote it:

```bash
AWS_ACCESS_KEY_ID=local AWS_SECRET_ACCESS_KEY=local aws dynamodb query \
  --table-name study-planner --endpoint-url http://localhost:8001 --region us-east-1 \
  --key-condition-expression "PK = :pk" \
  --expression-attribute-values '{":pk":{"S":"PLAN#<plan_id>"}}'
```

Then find which `SK` values exist and explain why `ACTIVITY#0010` would still sort after
`ACTIVITY#0009`.

## 9. What Slice 2 builds on

The ordered topics become the input the AI agent must explain, and the transaction is extended so
explanations and model metadata are saved atomically with the plan.
