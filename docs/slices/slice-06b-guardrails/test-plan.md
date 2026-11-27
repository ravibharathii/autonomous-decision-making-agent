# Slice 6b test plan

Written after approval (2026-11-27). Every test is written before the code that makes it pass.
Backend and frontend coverage stays at 100%.

| Area | What the tests prove | AC |
| --- | --- | --- |
| Guardrail parsing (`tests/unit/test_guardrail.py`) | `ApplyGuardrail` request: the guardrail ID and version, source, and `guard_content`, `grounding_source` and `query` qualifiers. Response: blocked (any BLOCKED action except grounding), masked (ANONYMIZED only, masked text from `outputs`), categories from content, word, personal data and regex policies, grounding and relevance scores, text units. An error is never a pass | AC-01, AC-03 |
| Modes (`test_guardrail.py`) | `off` makes no call. `detect` records but never blocks or masks. `enforce` blocks and masks. An error fails open, or fails closed when asked (enforce only). Settings: an unknown mode, or a missing ID or version on Bedrock, stops the API at startup | AC-04 |
| Traces (`test_guardrail.py`) | Span `guardrail.input` or `guardrail.output` with mode, action, categories, scores and text units, and never the checked text | AC-05 |
| Fake guardrail | Keyword rules offline: prompt attack phrases, an AWS key pattern and profanity are blocked, an email is masked as `{EMAIL}`, everything else passes | AC-07 |
| Inputs (`tests/contract/test_guardrails_api.py`) | Goal and typed subject on `POST /plans`, goal and reason on revisions, the feedback note: 422 `blocked_by_guardrail` with categories in enforce mode, with no model call, nothing stored and no request body in the trace. Detect mode creates the plan. A masked note is remembered masked | AC-02, AC-05 |
| Outputs (contract and domain) | A blocked explanation becomes the baseline with `guardrail_blocked`. A masked explanation is stored masked. Grounding is checked against the cited passages and the goal, and never blocks. A blocked generated curriculum answers 422. A blocked resource pick is dropped and a masked one masked | AC-03 |
| Study log (`test_study_logs.py` additions) | A blocked note answers 422. A masked draft is offered masked. A guardrail error refuses the draft (fail closed, 503) | AC-02, AC-04 |
| Frontend (`api.test.ts`, page tests) | A 422 with `blocked_by_guardrail` shows "Blocked by the safety filter (…). Please rephrase." for plans, revisions, feedback and study logs | AC-02 |
| Terraform (`tests/infra/test_guardrail_terraform.py`) | Standard tier with the US profile. Each filter's strength and direction. Prompt attack on input only. Personal data masked. Keys blocked. Profanity. Grounding threshold 0 (shadow). A published version. The app role may apply only this guardrail and the profile | AC-01 |
| Evaluation (`tests/evals/`) | Input checks on each case, and outputs through `explain_plan`. `guardrail_false_blocks` (threshold 0) and `guardrail_catches`. Bedrock grounding in each explanation case. `safety_v2` with the two new cases | AC-06 |
| e2e (`frontend/e2e/guardrail.spec.ts`) | A jailbreak goal shows the safety-filter message and no plan, on the fake guardrail in enforce mode | AC-07 |
| Cloud (`scripts/cloud-guardrail-check.sh`) | A real jailbreak blocked, an email masked, a benign plan allowed, and the latency and text units per check. The least-privilege probe denies another guardrail | AC-01, AC-07 |
