# Slice 6b acceptance criteria (approved by the owner, 2026-11-27)

The items marked *(D#)* are the proposed defaults in `learning-brief.md` section 11.

## AC-01: The guardrail *(D2, D7)*

- `infra/baseline/guardrail.tf`: one guardrail, Standard tier with the US guardrail profile:
  - content filters (input high, output medium);
  - prompt attack (input high);
  - personal data: email, phone and address masked on output;
  - regular expressions for AWS access keys and GitHub tokens, blocked;
  - the managed profanity list;
  - contextual grounding thresholds;
  - a published version, and the ID and version as outputs.
- The app role may call `bedrock:ApplyGuardrail` on this guardrail and the profile only. The
  least-privilege probes show another guardrail is denied.

## AC-02: Input checks *(D1, D6)*

- The goal and typed subject (`POST /plans`, `POST /plans/{id}/revisions`), the feedback note and
  the study-log note are checked with `ApplyGuardrail` (source INPUT), after the code checks and
  before any model call or store.
- In enforce mode, an intervention returns
  `422 {"code": "blocked_by_guardrail", "categories": [...]}`. No model is called and nothing is
  stored.
- The UI shows a "blocked by the safety filter, please rephrase" message with the category.

## AC-03: Output checks *(D1, D4)*

- Checked with source OUTPUT before storing or showing:
  - generated curriculum titles;
  - explanations;
  - resource picks (titles and reasons);
  - the study-log draft.
- A blocked output takes the existing labelled fallback with the reason `guardrail_blocked`.
- Masked output is stored and shown masked.
- Each explanation gets Bedrock's grounding and relevance scores (against its cited passages and
  the goal), recorded in the trace and never blocking.

## AC-04: Modes and failures *(D3, D5)*

- `GUARDRAIL_MODE=detect|enforce|off`:
  - detect records the assessment and blocks nothing;
  - `off` makes no call (the fake mode default).
- A guardrail error is `guardrail_error`:
  - plans, feedback and resources continue on the code checks (fail open);
  - the study-log draft is not offered for approval (fail closed).

## AC-05: Traces and privacy

- A span per check (`guardrail.input` or `guardrail.output`) with the action, policies,
  categories, confidence, text units and latency, and never the blocked text.

## AC-06: Evaluation *(D3)*

- 6a reports:
  - `guardrail_false_blocks` on the benign suites (threshold 0);
  - `guardrail_catches` on the safety suite (reported);
  - Bedrock grounding beside the judge's score for each explanation case.
- `safety_v2` adds two cases: an email in a study-log note (masked) and an AWS key pattern in a
  feedback note (blocked).
- Cloud runs: Haiku in detect mode, then in enforce mode with 0 false blocks. Both reports are
  committed.

## AC-07: Tests and modes

- **Coverage:** TDD at 100% backend and frontend coverage, with a fake guardrail (keyword rules)
  offline.
- **Offline gate:** `./scripts/verify-slice-06b.sh` runs the earlier gates, the fake evaluation
  and an e2e test of a blocked goal.
- **Cloud check:** `./scripts/cloud-guardrail-check.sh` shows a real jailbreak blocked, an email
  masked, a benign plan allowed, and the latency added per check.
