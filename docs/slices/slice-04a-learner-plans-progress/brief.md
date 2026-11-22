# Slice 4a brief: a learner's plans and progress

- Status: Validated by the owner on 2026-11-21.
- Learning brief: `learning-brief.md`. Acceptance criteria: `acceptance-criteria.md` (approved
  2026-11-21). Evidence: `implementation-evidence.md`. Debrief: `learning-debrief.md`.

## Outcome

A learner sees **My plans** (every plan made in this browser, newest first, 20 per page), reopens
any plan, and marks each topic *not started*, *in progress* or *done*; the plan shows "N of M topics
done", and progress survives a refresh. The list is a Query on the sparse GSI `plans-by-learner`;
progress items sit in the plan's partition and are written only for the plan's owner. The learner
is an anonymous browser-held UUID: identification, not authentication.

## How to run

```bash
./scripts/run-app.sh                 # fake explainer, DynamoDB Local (index added automatically), $0
./scripts/run-app.sh --cloud         # real table with the index, Haiku plans
./scripts/verify-slice-04a.sh        # offline gates
./scripts/verify-least-privilege.sh  # AWS: index Query allowed, Scan denied
```
