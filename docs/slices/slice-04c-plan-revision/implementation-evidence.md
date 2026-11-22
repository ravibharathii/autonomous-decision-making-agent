# Slice 4c implementation evidence

- Dates: 2026-11-21 (built) and 2026-11-22 (cloud verification).
- Branch: `slice-03a-aws-baseline-observability`, after the Slice 4b commit `a2e38aa`.
- Acceptance criteria and defaults approved by the owner on 2026-11-21:
  - done topics are frozen;
  - at most 20 versions per plan;
  - the reason is optional, up to 280 characters;
  - the goal may change but the subject may not;
  - My plans keeps showing the version 1 goal;
  - each revision writes one memory event.
- No new dependency, no new AWS resource, one IAM action added (`dynamodb:UpdateItem`), approved
  by the owner.

## TDD cycles

| Cycle | Scope | Red observed | Green |
| --- | --- | --- | --- |
| 1 | Revision domain: real changes only, next version, frozen topics, minutes over what is left, reason passed to the agent, labelled baseline, nothing left, `plan.freeze` and `plan.diff` spans (AC-04, AC-05) | `ImportError: ConstraintChange` | 7 domain tests |
| — | Prompt `plan_explainer_v4` with the revision reason as untrusted data | Not observed separately (test written after the prompt change) | 1 unit test; 4 tests updated to the new prompt version |
| 2 | Versions on DynamoDB Local: version 1 is unchanged, `V#000n` keys, sparse index kept, history, unknown versions, stale version writes nothing, owner condition, **two threads racing**, round trip of what changed (AC-02, AC-03) | `ImportError: VersionConflictError` | 9 integration tests; 5 existing tests now expect `latest_version = 1` |
| 3 | API: revise, history, versions, `409` stale, nothing left, version limit, lost race, baseline, memory event, memory failure, traces vs logs (AC-01 to AC-06, AC-09) | 22 failed | 23 contract tests; 363 backend tests at 100% |
| 4 | IAM statement includes `UpdateItem` on the plan table only (AC-08) | 1 failed | infra test |
| 5 | API client: revise (conflict carries the current version), history, version (AC-07) | 5 failed | 23 tests |
| 6 | Page: revise form (only changed fields sent), what changed, conflict and Reload, history, read-only older version, back to latest (AC-07) | 10 failed | 100 frontend tests at 100% |
| — | Browser journeys: revise and history; two tabs racing | Not observed separately | 2 new, 13 Chromium in total |
| — | Defect: a reason ending in "." gave "deploy.. Changes" in memory | 1 failed | fixed |

## Final offline verification

`./scripts/verify-slice-04c.sh` exited 0, with no AWS calls and no cost:
- **Infrastructure:** checkov 59 passed, 0 failed, 13 skipped.
- **Backend:** ruff and strict mypy clean; 362 tests at 100% statements and branches. The later
  defect fix brought the total to 363, still at 100%.
- **Frontend:** lint and typecheck clean; 0 npm vulnerabilities; 100 tests at 100% on all four
  measures.
- **Browser:** Chromium 13 passed, 1 skipped.
- **Traces:** Langfuse received the browser journey's trace.

## AWS change (approved by the owner)

- **`make cloud-plan`:** `aws_iam_role_policy.app` updated in place (adds `dynamodb:UpdateItem`).
  0 to add, 1 to change, 0 to destroy. The pay-per-use policy passed.
- **`make cloud-apply`:** applied in 0 s.
- **`./scripts/verify-least-privilege.sh`:** **22/22 PASS**. The two new checks:
  - *app: update an item in its table: allowed*. The probe is conditional on
    `attribute_exists(PK)` against a key that does not exist, so nothing is written.
  - *app: update an item in another table: denied*.

## Cloud journey (approved by the owner; Haiku 4.5, AWS table, AgentCore Memory)

| Step | Result |
| --- | --- |
| Create a plan (300 min × 8 weeks), mark Agent Fundamentals *done* | `201` agent plan, 6,909 / 1,051 tokens; progress `200` |
| Revise: 120 min per week, reason "I have less time now; focus on what I need to deploy." | `201` version 2, agent, 6,855 / 866 tokens, 3 searches, 2 turns, 6.5 s. Agent Fundamentals frozen (467 min, 2 citations). The remaining minutes are 258 + 222 + 148 + 332 = **960**. AgentCore Runtime got the most |
| Revise again from version 1 (stale) | `409` `{"message": "This plan changed…", "current_version": 2}`, with no model call |
| Revise from version 2: new goal | `201` version 3; what changed lists the goal and four topics' minutes |
| History, and version 1 | Versions 1, 2, 3 with reasons and constraints. Version 1 is identical to its creation response, apart from `latest_version` and today's progress |
| Another learner revises | `404` |
| Next activity | Strands Fundamentals, 120 min (the version 3 weekly limit) |
| **Two concurrent revisions from version 3** | One `201` (version 4, "race a"), one `409`. History shows exactly one version 4 |
| DynamoDB items (owner's console view) | `META latest_version=4`; `ACTIVITY#0001` to `#0005` untouched; `PROGRESS#agent-fundamentals`; `V#0002`, `V#0003` and `V#0004`, each with `#ACTIVITY#0001` to `#0005` |
| Memory events (this plan's session) | One per revision, for example "I revised my plan. Reason: race a. Changes: target weeks 8 → 6.", plus the suggestion event |

**Cost:** about $0.06 in total.
- 6 Haiku runs (1 plan, 4 revisions including the race loser, 1 suggestion): about 37,400 input
  and 4,600 output tokens.
- Knowledge Base searches, DynamoDB and Memory: fractions of a cent.
- Per revision: about $0.012.

Langfuse traces:
- **Revision 1, `b4b3c9c4bc3c14bc31eaf3f232cd1d0f`:** `plan.revise` (result created, 1 → 2),
  then `plan.freeze`, `plan.explain` with agent turns and searches, `plan.diff`,
  `DynamoDB.TransactWriteItems` and `memory.remember`.
- **Stale request, `76b49da7cd1dec1310323c62c526fd88`:** `plan.revise` with result conflict;
  no model call and no write.
- **Revision 2, `55933c3fedd7920fd5ba4fde10209ff9`.**
- **Race winner, `9b2addf1d0c7822981c1f99172a62c78`.**
- **Race loser, `fc9df8e247c7ef2a3673492e2de62980`:** the full agent path, then
  `DynamoDB.TransactWriteItems` **ERROR** `TransactionCanceledException`, then `plan.revise`
  409.
- **App log:** three `plan_revised plan_id=… from_version=… to_version=… source=agent
  fallback_reason=None` lines. Neither the learner ID nor any reason text appears in it.

## Acceptance criteria evidence

- **AC-01:**
  - contract tests: `201`; `400` without the header; `404` for another learner or an unknown
    plan; `422` for nothing changed, a blank reason only, invalid values, a reason over 280
    characters or `expected_version` 0;
  - cloud run.
- **AC-02:**
  - integration tests: version 1 items unchanged after a revision, and history;
  - contract tests: version 1 is unchanged, unknown versions return `404`;
  - cloud run: version 1 identical.
- **AC-03:**
  - integration tests: a stale version writes nothing; two threads produce exactly one created
    and one conflict;
  - contract tests: stale and lost-race `409`;
  - browser test: two tabs;
  - cloud run: concurrent requests, one `201` and one `409`.
- **AC-04:**
  - domain tests: frozen topics, budget sum, baseline fallback, nothing left;
  - contract tests: nothing left, 20-version limit;
  - cloud run: 960 minutes.
- **AC-05:**
  - domain tests: real changes only, per-topic changes, frozen topics, unchanged minutes not
    listed;
  - integration test: round trip.
- **AC-06:**
  - contract tests: progress and next activity on the latest version; memory event text; memory
    failure still gives `201`;
  - cloud run.
- **AC-07:** page tests and browser journeys.
- **AC-08:** infra test, plan and apply, least privilege 22/22, checkov and cost policy.
- **AC-09:**
  - contract test: `plan.revise` results, `plan.freeze`, `plan.explain`, `plan.diff` and
    `memory.remember`; no reason or learner ID in logs;
  - Langfuse traces above.
- **AC-10:** the gates above; no test calls AWS.

## Decisions made while building (for the owner's review)

1. **Two layers of conflict detection.** The API compares `expected_version` with the latest
   version before calling the model. That check is cheap and stops stale screens. The
   transaction condition stops true races. The race loser has already spent one model call (about
   $0.012).
2. **The conflict response is structured:** `{"message", "current_version"}`, so the page can
   say which version to reload.
3. **Only changed fields are sent.** The form is pre-filled, and the page sends only the values
   that differ.
4. **The reason is stored in the trace as `revision.reason.content`.** The sanitizer drops any
   attribute with "content" in its key when `TRACE_CONTENT=false`, so the reason is removed with
   the rest of the trace content.

## Defects found and resolved

1. **A double full stop in the memory text** when the reason ended with ".". Found in the cloud
   memory events, covered by a test, and fixed.
2. **Two page tests assumed the wrong state.** The history list toggles open and closed, and
   version 1 of a version-1 plan is the latest version. Both tests were corrected.

## Things learned

- A conditional `Update` inside `TransactWriteItems` is enough for optimistic concurrency.
  DynamoDB cancels the whole transaction, so the new version's items are never orphaned.
- The race loser's trace shows exactly where it lost: the transaction, after the model call.
- Keying progress by topic in 4a meant versions needed no data migration at all.
