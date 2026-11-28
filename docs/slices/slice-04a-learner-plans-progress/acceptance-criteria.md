# Slice 4a acceptance criteria (approved by the owner on 2026-11-21)

## AC-01: Anonymous learner ID

The browser creates a random UUID on first visit, stores it in `localStorage` and sends it as
`X-Learner-Id` on create, list and progress requests. The server accepts only a valid UUID; a
missing or invalid one gives `400` on those requests. `GET /plans/{id}` stays open by link and does
not return the learner ID. The UI states that the list belongs to this browser and is not a sign-in.

## AC-02: My plans

`GET /plans` returns the caller's plans newest first: plan ID, subject, goal, status and created
time, 20 per page with an opaque `next_cursor`; an invalid cursor gives `400`. It is served by a
Query on the sparse GSI `plans-by-learner`, never a Scan. Another learner's plans and plans created
before this slice never appear. The page lists the plans, opens one on click, and shows a plan just
created even before the index has caught up.

## AC-03: Record progress

`PUT /plans/{id}/progress/{topic_id}` with `{"status": "not_started" | "in_progress" | "done"}`
stores one progress item per topic with `updated_at`, conditional on the plan existing and
belonging to the caller (`404` otherwise, also for an unknown topic; `422` for an invalid status).
Repeating a request is harmless. The plan and its activities are never modified.

## AC-04: Progress shown and restored

Each activity has a status control; the plan shows "N of M topics done". `GET /plans/{id}` returns
each topic's status (`not_started` when none recorded), so refresh and reopening from My plans show
the same progress.

## AC-05: Infrastructure by Terraform, least privilege

Terraform adds the GSI in place (the plan shows no replacement) and lets the app role Query only
that table's indexes; no other permission is added. `checkov`, the banned-resource policy and the
`infracost` $1 per month idle ceiling pass, and the least-privilege script gains a check for the
index. DynamoDB Local gets the same index, including on an existing local table. Applying the
change to AWS is a separate owner-approved step.

## AC-06: Visible in traces, private in logs

Traces show the list Query (with the index name), the progress transaction and the learner ID on
the request span. Logs record plan ID, topic and status, never the learner ID.

## AC-07: Tests and modes

Repository behaviour (index query order, paging, sparse index, conditions, idempotency) is tested
against DynamoDB Local; API contracts cover every status code above; page tests and one browser
journey (create two plans, list, reopen, mark progress, refresh) pass. `--fake`, `--local` and
`--cloud` behave the same; no test calls AWS. 100% coverage as before.
