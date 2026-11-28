# Slice 4c acceptance criteria (approved by the owner on 2026-11-21, defaults accepted)

## AC-01: Revise a plan

`POST /plans/{plan_id}/revisions` requires the owner's `X-Learner-Id`.
- It returns `400` without the header and `404` for an unknown plan or another learner's plan.

The body holds:
- `expected_version`;
- any of `weekly_minutes`, `target_weeks` and `goal` (the same limits as when creating a plan);
- an optional `reason` of up to 280 characters.

It returns `422`:
- when nothing changes and no reason is given;
- when any value is invalid.

On success it returns `201` with the new version, numbered the previous version plus one.

## AC-02: Versions are immutable

A revision never changes the items of any earlier version.
- `GET /plans/{plan_id}/versions/{n}` returns version *n* exactly as it was created, with today's
  progress statuses. It returns `404` for a version that does not exist.
- `GET /plans/{plan_id}/versions` lists every version: number, `created_at`, reason,
  `weekly_minutes`, `target_weeks` and goal, oldest first.
- `GET /plans/{plan_id}` returns the latest version.

Plans created before this slice are version 1 and need no migration.

## AC-03: No lost updates

The new version's items and the move of `META.latest_version` are written in one
`TransactWriteItems` call. The pointer only moves if `latest_version` still equals
`expected_version`. A stale `expected_version`, or a revision that loses a race, returns `409`
with the current version number, and nothing is written. Both cases are tested, including two
concurrent revisions from the same version.

## AC-04: Finished topics stay, the rest is re-planned

Topics marked *done* are copied unchanged: explanation, minutes and citations.
- The remaining topics are explained by the Slice 3c agent loop (prompt `plan_explainer_v4`), with
  the new constraints and the reason given to the model as untrusted data.
- Their minutes are split from `weekly_minutes × target_weeks`, and the remaining minutes always
  sum exactly to that budget.
- If the agent fails, the version is created as a labelled baseline with a fallback reason.
- When every topic is *done*, the request returns `409` ("Nothing left to re-plan").
- A plan holds at most 20 versions; past that, the request returns `409`.

## AC-05: What changed

Every version above 1 stores and returns `what_changed`, computed by code against the previous
version:
- constraint changes, as field, before and after;
- per-topic minutes before and after;
- the list of frozen topics.

Unit tests cover every kind of change. No model output is used to build it.

## AC-06: Progress, suggestions and memory follow the latest version

- Progress recorded before a revision appears on the new version, with no copying.
- `PUT …/progress/{topic}` and `POST …/next-activity` use the latest version.
- The revision reason and changes are stored as one learner memory event. A memory failure does
  not fail the revision.

## AC-07: UI

An open plan shows:
- a **Version n** badge;
- **Revise this plan**: a form pre-filled with the current values and a reason field;
- after revising, the new version with a **What changed** list.

**Version history** lists the versions, and opening an older one shows a read-only view (no
progress controls, no revise button) with **Back to the latest version**.

A `409` shows "This plan changed. Reload to see the latest version." Loading and error states are
shown.

## AC-08: Infrastructure and least privilege

The only AWS change is `dynamodb:UpdateItem` on the plan table, added to the app role.
`verify-least-privilege.sh` still passes, with one new check: the app may update an item in its
table and is denied an update on another table. Checkov and the cost policy pass.

## AC-09: Visible in traces, private in logs

These spans exist:
- `plan.revise`, with `revision.from_version`, `revision.to_version` and `revision.result`
  (created, conflict, or nothing_left);
- `plan.freeze`, with the frozen topic IDs;
- the agent spans;
- `plan.diff`;
- `DynamoDB.TransactWriteItems`.

The reason may appear in traces, but never in logs. The log line is
`plan_revised plan_id=… from_version=… to_version=… source=… fallback_reason=…`.

## AC-10: Tests and modes

- TDD with 100% backend and frontend coverage.
- Integration tests on DynamoDB Local cover versions, the pointer condition and a race.
- No test calls AWS. `--fake`, `--local` and `--cloud` all support revisions.
- `./scripts/verify-slice-04c.sh` runs every offline gate.
- Browser journeys cover revise, what changed, history, an older version, and a conflict.

## Defaults (approved)

- **Done topics:** frozen; only the remaining topics are re-planned.
- **Version limit:** 20 per plan.
- **Reason:** optional, up to 280 characters.
- **Goal changes:** allowed.
- **Subject changes:** not allowed; that means a new plan.
- **My plans:** keeps showing the version 1 goal, with no badge; the version shows on the opened plan.
- **Memory:** a revision writes one memory event.
