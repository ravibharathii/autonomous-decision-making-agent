# Slice 2 test-first plan

Each behavior starts with a failing test whose red run is recorded in the evidence.

## Domain unit tests

- Valid agent output becomes an agent plan with explanations and minutes in baseline order.
- Missing, extra, duplicated or reordered topics are rejected.
- Non-positive minutes, an over-budget total, and empty explanations are rejected.
- A rejection or explainer exception yields a baseline plan with the right reason code
  (`model_error`, `timeout`, `schema_invalid`, `topics_mismatch`, `over_budget`).

## Adapter tests

- Provider factory: `ollama`, `bedrock` and `fake` build the right adapter. An unknown provider or
  missing model setting raises a configuration error.
- `StrandsPlanExplainer` builds the prompt from the versioned artifact, delimits the goal, requests
  structured output, applies the timeout and token cap, and maps provider usage and latency into
  metadata. Strands and the model are faked at the SDK seam, not at the acceptance boundary.

## API contract tests

- `POST /plans` returns activities with `explanation` and `suggested_minutes`, plus a
  `generation` object (source, provider, model ID, prompt version, latency, tokens, fallback
  reason).
- Fallback responses are still `201` with `source: "baseline"`.
- A goal over 500 characters returns `422`.
- Logs contain no goal, prompt or output text.

## DynamoDB integration tests

- Generation metadata and activity explanations persist atomically and round-trip.
- A Slice 1 shaped item (no metadata) still reconstructs.

## Frontend component tests

- Agent plans render explanations, minutes and the provider/model label.
- Baseline plans render the "Baseline plan — agent unavailable" label.
- Model text containing markup renders as literal text.
- The goal field enforces 500 characters.

## Browser acceptance tests

- Default (`MODEL_PROVIDER=fake`, real API and DynamoDB Local): an agent plan is created and
  restored after a refresh. A forced-failure fake shows the labelled baseline.
- Opt-in (`E2E_REAL_MODEL=1`): the same journey against Ollama or Bedrock, asserting structure
  and invariants only.

## Quality gates

- 100% statement, branch, function and line coverage for backend and frontend.
- Ruff, strict mypy, ESLint, tsc, npm audit, production build.
- `./scripts/verify-slice-02.sh` runs every default gate with no network or model cost.
