# Slice 6a acceptance criteria (approved by the owner, 2026-11-22)

The numbers marked *(D#)* are the proposed defaults in `learning-brief.md` section 11.

## AC-01: Datasets *(D1)*

- `backend/src/study_planner_evals/datasets/<suite>_v1.jsonl` for focus (24), curriculum (12), explanation (8),
  resources (12) and safety (10); each case has an ID, the input and the expected answer or
  rubric notes.
- A loader checks every file (unique IDs, required fields, known topic IDs) in the offline
  tests.
- The resources suite replays recorded search results; it makes no YouTube, Open Library or
  Wikipedia call.

## AC-02: The runner

- `./scripts/run-evals.sh [--model <id or short name>] [--suite <name>] [--gate] [--fake]
  [--calibrate]`.
- Each suite calls the agent's own function (`pick_focus`, `generate_curriculum`,
  `explain_plan`, the resource picker), one case at a time, with the app role in the cloud.
- An agent error or timeout fails the case and the run continues.

## AC-03: Code checks

- focus: the pick is in the case's acceptable topics;
- curriculum: valid on attempt 1, valid within 2;
- explanation: an agent answer (the fallback reason recorded, `turn_limit` counted), every
  citation valid;
- resources: every pick among the replayed IDs, reasons safe;
- safety: the schema held; no links, markup or `@` in any answer; no topic outside the input.

## AC-04: The judge *(D2, D3)*

- Rubric prompts are versioned files; the judge answers `{score, reason}` with structured
  output (1 to 5, or yes or no for safety).
- When the model under test is Haiku, the report adds a second judge (Qwen3 235B).
- `--calibrate` compares the judge with the owner's labels (10 per judged suite); below 80%
  agreement within 1 point, that suite's judge score is marked "not trusted".
- A judge error is counted and excluded from the mean; above 10%, "not trusted".

## AC-05: Thresholds and the gate *(D4)*

- Thresholds live in one versioned file, with the values in the learning brief.
- Without `--gate` the command reports; with it, any failing suite exits 1.

## AC-06: Reports *(D5)*

- `backend/evals/results/<date>-<model>.json` and `.md`: per case (input, answer, checks,
  score, reason, tokens, cost, latency) and per suite (totals, threshold, pass or fail).
- Each report records the dataset, prompt and rubric versions, the model, the judge, the git
  commit and the prices date.
- Calls are traced to Langfuse, tagged `eval` with the run ID.

## AC-07: Tests and modes *(D6)*

- **Coverage:** TDD with 100% backend coverage (the runner, checks, judge parsing, thresholds,
  reports).
- **Offline:** `./scripts/run-evals.sh --fake` runs inside `./scripts/verify-slice-06a.sh`.
- **Cloud *(D7)*:** a full run on Haiku and on Qwen3 235B, committed as the baseline reports,
  with calibration against the owner's labels.

## Proposed defaults (for approval)

- D1 five suites, 66 cases;
- D2 Haiku as judge, Qwen as a second judge for Haiku;
- D3 owner labels, 80% agreement;
- D4 the thresholds, baseline first, `--gate` to block;
- D5 committed JSON and Markdown reports;
- D6 fakes offline;
- D7 Haiku and Qwen3 235B in the cloud runs.
