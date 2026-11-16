# Slice 2 implementation evidence

- Date: 2026-11-15
- Branch: `slice-02-strands-planning-agent` (from Slice 1 commit `72446f3`)
- Acceptance criteria approved by the owner on 2026-11-15.
- Dependency added: `strands-agents[ollama]` 1.65.0 (with `ollama` 0.6.3).

## TDD cycles

| Cycle | Scope | Red observed | Green |
| --- | --- | --- | --- |
| A | Explanation service, validation, fallback, timeout (AC-01/02/03) | `ModuleNotFoundError: study_planner_api.explainer` | 15 domain tests |
| B | Provider switch, fake explainer, Strands adapter (AC-04) | `ModuleNotFoundError` for `fake_explainer`, `strands_explainer` | 31 unit and domain tests |
| C | API contract, goal limit, startup failure, logging (AC-01/03/04/05/06) | 4 failures: missing `generation`/`explanation` fields, 501-char goal accepted, bad provider did not raise, log lacked metadata | 46 tests |
| D | DynamoDB persistence (AC-05) | Round-trip lost `activities` explanations and `generation` | 51 tests, 100% |
| E | Frontend labels, explanations, plain-text rendering, goal limit | 4 component failures | 19 tests, 100% |
| F | Browser acceptance (fake provider and opt-in real model) | Not observed: written after cycle E, so they passed on first run | 5 default Chromium tests |
| G | Fallback diagnostics (defect found during the Bedrock run) | Log assertion failed (no record) | 52 tests, 100% |

## Final verification

Command: `./scripts/verify-slice-02.sh` exit 0 (`MODEL_PROVIDER=fake`, no network or model cost).

- Backend: ruff and strict mypy pass; 52 tests; 378/378 statements and 48/48 branches (100%).
- Frontend: lint, typecheck and `npm audit` (0 vulnerabilities) pass; 19 tests; 60/60 statements,
  30/30 branches, 22/22 functions, 59/59 lines (100%). Production build passes.
- Chromium: 5 passed and 1 skipped (the opt-in real-model test). Covers the Slice 1 journeys, an
  agent-explained plan restored after a refresh, and the labelled baseline after a simulated agent
  failure.

## AC-07 real-provider proof

### Ollama (local): passed

- Direct call, `qwen3.6:35b-a3b`: `source=agent`, latency 27,144 ms, 833 input / 1,547 output
  tokens, minutes 200+300+250+350+340 = 1,440 against a budget of 240 × 6 = 1,440.
- Browser: `MODEL_PROVIDER=ollama OLLAMA_MODEL=qwen3.6:35b-a3b PLANNER_TIMEOUT_SECONDS=180
  npm run test:e2e:real` gave 1 passed (19.7 s). Schema, invariants and persistence after a
  refresh were all verified.
- Quality observation: some explanations are confidently wrong (Strands is described as part of
  AgentCore execution logic). Invariants hold, but content is not grounded. That is expected until
  Slice 3 supplies administrator-approved course material.

### Amazon Bedrock (cloud): passed with Claude Haiku 4.5

- The owner enabled `us.anthropic.claude-haiku-4-5-20251001-v1:0` in us-east-2.
- First browser run (prompt v1, model-chosen minutes): fell back with `over_budget`. The minutes
  Haiku suggested exceeded 240 × 6 = 1,440 (2,918 ms, 1,184 input / 436 output tokens). The test
  also waited its full 200 s for a label that could not appear. It now fails as soon as either
  label shows.
- Owner decision: move the arithmetic out of the model (AC-02 revised, prompt `plan_explainer_v2`).
- After the change, direct calls gave `source=agent`: AWS took 3,025 ms (1,245 in / 423 out) and
  totalled 2,400 of 2,400; Azure took 3,119 ms (1,253 in / 478 out) and totalled 2,400 of 2,400.
- Browser: `MODEL_PROVIDER=bedrock BEDROCK_MODEL_ID=us.anthropic.claude-haiku-4-5-20251001-v1:0
  npm run test:e2e:real` gave 1 passed (3.7 s).
- Approximate cost of all Bedrock calls in this slice: under $0.03 at list price.

### Amazon Bedrock: earlier access denials

- `aws bedrock list-inference-profiles --region us-east-2` lists `us.anthropic.claude-opus-5-5`
  and `us.anthropic.claude-haiku-5-5` as ACTIVE.
- Owner approved one Opus 5.5 run, then one Haiku 5.5 run. Both returned
  `AccessDeniedException: <model> is not available for this account` from `ConverseStream`
  in under 300 ms. No model ran, so there was no token cost.
- The application behaved as specified: each request fell back to the labelled baseline with
  `fallback_reason=model_error`.
- Remaining: the owner must grant Bedrock model access for the account, then rerun
  `MODEL_PROVIDER=bedrock BEDROCK_MODEL_ID=us.anthropic.claude-opus-5-5 npm run test:e2e:real`.

## Defects found and resolved

1. Fallback diagnostics were too coarse. The Bedrock denial showed only `model_error`, and
   finding the cause required reproducing the call. Fallbacks now log an `explainer_fallback`
   warning with the correlation ID, provider, model, reason and exception class name, never the
   exception message (which could contain account or learner data). Covered by a unit test.

2. Owner testing found that local plans fell back with `Baseline plan — agent unavailable`. The new
   `explainer_fallback` log showed `error_type=MaxTokensReachedException`. `qwen3.6` is a
   thinking model, and its hidden reasoning counts against the output cap. A 6-topic Azure plan
   with a long goal needed 2,185 output tokens, above the fixed 2,000 cap. Fix (test-first, red on
   missing `ExplainerOutputLimitError` and `model_max_tokens`): the cap is now configurable through
   `MODEL_MAX_TOKENS` (default 4,096), and hitting it is recorded as its own fallback reason,
   `output_limit`. Re-run: `source=agent`, 22,314 ms, 871 input / 2,185 output tokens. Backend: 55
   tests, 388/388 statements and 50/50 branches (100%). The worst-case Bedrock cost per plan rises
   with the cap (about $0.08 on Opus 5.5 at list price).

3. `qwen3.6:35b-a3b` still hit the 4,096-token cap during owner testing (`reason=output_limit`),
   because its hidden reasoning length varies. At the owner's request, the installed Gemma 4 models
   were compared on a 6-topic Azure plan and a 5-topic AWS plan, both with a long goal:

   | Model | Runs | Agent plans | Output tokens | Latency |
   | --- | --- | --- | --- | --- |
   | `gemma4:latest` | 6 | 6 | 1,056–1,851 | 12.4–35.0 s |
   | `gemma4:26b` | 2 | 2 | 2,160–2,803 | 24.1–37.5 s |

   `gemma4:latest` became the default local model for `run-slice-02.sh --local`.

4. Model arithmetic. Haiku 4.5 broke the time budget (see above). TDD red: `allocate_minutes` did
   not exist, and the schema still required `suggested_minutes`. Fix: the schema carries `weight`
   (1–10), `allocate_minutes` turns weights into minutes with integer largest-remainder rounding,
   a budget smaller than the topic count yields `budget_too_small` without calling the model, and
   the prompt moved to `plan_explainer_v2` (v1 kept as history). `over_budget` can no longer
   occur. Backend: 62 tests, 397/397 statements and 52/52 branches (100%).

## Design notes

- Strands has no built-in wall-clock timeout. The service runs the call in a worker thread and,
  on timeout, sets Strands' `cancel_signal` and falls back.
- A fresh, tool-free `Agent` is built per request, so no conversation state crosses learners.
- The learner goal reaches the model inside a JSON payload labelled as untrusted data. The output
  is accepted only if it matches the schema, keeps the baseline topics in order, and fits the
  budget.
- The fake provider's `#fail-agent` goal marker exists only to drive the fallback browser test. It
  is never active with a real provider.

## Known limitations

- Explanations are not grounded in course material (Slice 3).
- Bedrock is proven only with Claude Haiku 4.5; Opus 5.5 and Haiku 5.5 are not enabled on the account.
- Token usage for the fake provider is reported as 0.
- `model_error` groups all provider failures. The error class is in the logs, not in the
  persisted plan.
