# Slice 4a implementation evidence

- Date: 2026-11-21
- Branch: `slice-03a-aws-baseline-observability` (after the Slice 3c commit `1c4dbf6`)
- Acceptance criteria approved by the owner on 2026-11-21 (three progress states, page size 20,
  plans from before this slice not listed). Owner chose the GSI over a second learner item.
- No new dependencies. AWS change: one GSI on the existing table and one IAM statement.

## TDD cycles

| Cycle | Scope | Red observed | Green |
| --- | --- | --- | --- |
| 1 | Repository on DynamoDB Local: sparse GSI, newest first, paging, cursor checks, progress conditions and idempotency, local table upgrade (AC-02/03/05) | `ImportError: TopicProgress` | 16 integration tests |
| 2 | Terraform and code declare the same index and attributes (AC-05) | — (written with the Terraform change) | 2 infra tests |
| 3 | API: learner header, `GET /plans`, `PUT …/progress/{topic}`, statuses on activities, CORS, traces vs logs (AC-01–04/06) | 23 failed, 1 error | 248 backend tests, 100% |
| 4 | API client: learner ID, list, progress (AC-01/02/03) | 7 failed | 12 tests |
| 5 | Page: My plans, open, show more, status per topic, "N of M topics done", revert on failure (AC-02/04) | 9 failed | 69 frontend tests, 100% |
| — | Browser journeys: two plans, list, reopen, progress, refresh; another browser sees none | Not observed separately | 9 Chromium tests |

## Final offline verification

`./scripts/verify-slice-04a.sh` exit 0 on 2026-11-21 (no AWS calls or cost): checkov 59 passed,
0 failed, 13 skipped; the local table setup reported "Added the plans-by-learner index to the
existing local table"; backend ruff, strict mypy, 248 tests, 100% statements and branches; frontend
lint, typecheck, 0 npm vulnerabilities, 69 tests at 100% on all four measures, production build;
Chromium 9 passed, 1 skipped (opt-in real model); Langfuse received the browser journey's trace.

## AWS change (owner-approved)

- `make cloud-plan`: `aws_dynamodb_table.plans` and `aws_iam_role_policy.app` **updated in place**;
  0 to add, 2 to change, 0 to destroy; pay-per-use policy passed. `infracost` is not installed on
  this machine, so the idle-cost check was not run (a GSI on an on-demand table has no idle cost).
- `make cloud-apply`: the table update took **8 min 26 s** although the table held only a few
  items: Terraform waits until the new index is `ACTIVE`, and index creation has a fixed overhead.
- `./scripts/verify-least-privilege.sh`: 16/16 PASS, including *app: Query the plans-by-learner
  index: allowed*, *app: Scan the plan table: denied*, *admin: Query the index: denied*.

## Cloud journey (owner-approved, one Haiku plan)

| Step | Result |
| --- | --- |
| `POST /plans` (Haiku, Knowledge Base) | `201`, agent plan, 6,736 / 1,027 tokens (about $0.012), 6.9 s, `created_at` set, no learner ID in the body |
| `GET /plans` | the new plan listed on the first request (no index lag seen) |
| `PUT …/progress/agent-fundamentals` (owner) | `200`; `GET /plans/{id}` shows `done`, the other four `not_started` |
| Same `PUT` with another learner ID | `404` |

Langfuse traces:

- List `348cc6d2d2a2ca12d4555ffb3d3e0209`: `DynamoDB.Query` with
  `aws.dynamodb.index_name = plans-by-learner`, `scan_forward = false`; `learner.id` on `GET /plans`.
- Progress `d84850fd2d379ba8a950cedc982666ff` (200): `DynamoDB.Query` (consistent read of the plan)
  then `DynamoDB.TransactWriteItems` (condition check plus put).
- Progress `30c1cf9fba47baf27d0d63938e86a445` (404, other learner): only the `Query`; no write.
- App log: `progress_recorded plan_id=… topic_id=agent-fundamentals status=done`; the learner ID
  appears nowhere in the log.

## Acceptance criteria evidence

- **AC-01:** contract tests for missing, empty and non-UUID headers on create and list (`400`), and
  on progress; IDs normalised to lower case; `GET /plans/{id}` works without the header and never
  returns the learner ID; API client tests for one ID per browser and replacing a tampered value;
  the page states the list is not a sign-in.
- **AC-02:** repository tests (own plans only, newest first, legacy plans excluded, paging, cursor
  from another learner and malformed cursors rejected, sparse index holding only list fields);
  contract tests (page of 20 plus cursor, `400` for a bad cursor); page tests (list, open, show
  more, a just-created plan shown before the list catches up, no duplicates); cloud trace above.
- **AC-03:** repository and contract tests: per-topic items, idempotent repeat, `404` for another
  learner, an unknown plan or topic, a condition lost to a race; `422` for an invalid status; plan
  and activities unchanged.
- **AC-04:** contract tests (`progress_status` on every activity, `not_started` by default); page
  tests (status control, summary, revert and message on failure); browser journey with refresh.
- **AC-05:** Terraform plan and apply above; infra test keeping `main.tf` and `table_schema.py`
  aligned; least-privilege 16/16; local table upgrade test and verify-script output.
- **AC-06:** contract test (learner ID on all three request spans, absent from logs); Langfuse
  traces and app log above.
- **AC-07:** gates above; no test calls AWS.

## Defects found and resolved

1. **Two test modules with the same name** (`test_learner_plans.py` in contract and integration)
   stopped pytest collection. The integration one is now `test_learner_plans_repository.py`.
2. **An older browser test matched the goal twice** once My plans also showed it. It now reads the
   goal from the plan panel.
3. **A new API client test reused one `Response` body** for two calls. Each call now gets a fresh
   response.
4. **A new contract test tried to modify a frozen plan** to simulate a race. It now makes the
   repository's ownership condition fail directly.

## Things learned

- A GSI is declared with `key_schema` blocks in AWS provider 6.x; `hash_key` and `range_key`
  inside `global_secondary_index` are deprecated.
- Building an index on a near-empty table still took over eight minutes.
- The botocore instrumentation records `aws.dynamodb.index_name`, so the trace shows which access
  path a request used.
- Langfuse's v2 observations API returns span attributes only when asked
  (`fields=core,basic,metadata`).
