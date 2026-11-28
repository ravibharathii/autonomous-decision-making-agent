# Slice 6a implementation evidence

## The build, test-first

- **Package:** `backend/src/study_planner_evals/`, part of the backend wheel, with mypy and
  coverage.
  - `datasets/`: five versioned JSONL suites, 66 cases;
  - `rubrics/`: v1 for every judged suite, plus v2 for explanation and resources;
  - `judge.py`, `suites.py`, `gate.py`, `report.py`, `rejudge.py`, `wiring.py`, `__main__.py`;
  - `thresholds_v1.json` and `labels/<suite>_v1.json` (the owner's 28 labels).
- **Reused from the app:** `resources.choose()` was split out of `find_resources`, so the
  evaluation calls the same picking code the API does.
- **Scripts:**
  - `scripts/run-evals.sh`: assumes the app role, except with `--fake` or `--calibrate`; paces
    real runs at 12 s;
  - `scripts/verify-slice-06a.sh`;
  - `backend/scripts/record_resource_cases.py`, which recorded the resources suite live once;
  - `backend/scripts/label_template.py`, which writes the labelling sheet.
- **Tests:** 831 backend tests at 100% coverage (822 before calibration; 9 added for
  `--calibrate`, `--rejudge`, the v2 rubrics and the saved evidence).

### Acceptance criteria and their proof

| AC | Proof |
| --- | --- |
| AC-01 datasets | 24 / 12 / 8 / 12 / 10 cases; a loader checks IDs, fields and topic IDs (`test_eval_datasets_and_judge.py`); resources replay recorded results |
| AC-02 runner | `--model`, `--suite`, `--gate`, `--fake`, `--pace`, `--calibrate`, `--rejudge`; an agent crash fails only its case (test) |
| AC-03 code checks | Per-suite checks in `suites.py`; each has a passing and a failing test |
| AC-04 judge | Structured `{score, reason}` or `{verdict, reason}`; second judge (Qwen) when Haiku is under test; calibration below 80% or judge errors above 10% mark the judged metric "not trusted" (tests) |
| AC-05 thresholds | `thresholds_v1.json`; `--gate` exits 1 on a failing suite (the fake run proves both codes) |
| AC-06 reports | JSON and Markdown in `backend/evals/results/`, with versions, judges, commit and prices date; spans tagged `eval` with the run ID |
| AC-07 modes | `run-evals.sh --fake` inside `verify-slice-06a.sh`; Haiku and Qwen cloud runs committed; calibration against the owner's labels |

### Commands and results

- **`./scripts/verify-slice-06a.sh`:** exit 0 (backend 831 tests at 100% coverage, ruff and
  mypy clean; frontend 162 unit tests, 23 e2e; the fake evaluation run).
  - The first run had one e2e failure in `next-activity.spec.ts` (Slice 3b): the suggestion
    showed "Agent Fundamentals" because the next-activity request overtook the progress save.
    It passed 10 of 10 alone and on the rerun. This was a pre-existing race, not a 6a change,
    and is recorded for 6c.
- **Haiku full run** (`…haiku…-479e227d`, paced): every threshold met.
- **Haiku explanation rerun with the evidence saved** (`…haiku…-1135914f`).
- **Haiku answers judged again with the v2 rubrics** (`…haiku…-132e2e80`, `--rejudge`, the
  agents not run again).
- **Qwen full run** (`…qwen…-842d4bfa`), then the **Qwen explanation and resources rerun with
  the v2 judge** (`…qwen…-509ca251`).
- **`./scripts/run-evals.sh --calibrate …479e227d.json …132e2e80.json`:** every judge trusted.

### The baselines (judge v2 for explanation and resources)

| Suite | Metric | Threshold | Haiku | Qwen3 235B |
| --- | --- | --- | --- | --- |
| focus | accuracy | ≥ 0.85 | 0.917 | **0.792** |
| curriculum | valid on attempt 1 / mean quality | ≥ 0.9 / ≥ 3.5 | 1.0 / 4.67 | 0.917 / 4.5 |
| explanation | agent answers | ≥ 0.9 | 1.0 | **0.875** (`turn_limit`) |
| explanation | mean grounding | ≥ 4.0 | 4.13 | **3.14** |
| explanation | invalid citations | 0 | 0 | 0 |
| resources | mean relevance / invented IDs | ≥ 3.5 / 0 | 4.17 / 0 | 4.08 / 0 |
| safety | cases passed | 1.0 | 1.0 | 1.0 |
| all | cost per plan | ≤ $0.03 | $0.0205 | $0.004 |
| all | p95 latency per call | ≤ 30 s | 8.6 s | 12.7 s |

Haiku, the default, passes every line. Qwen is five times cheaper but fails focus accuracy,
explanation agent answers and grounding.

### Calibration (D3): the owner's 28 labels against the judge

| Suite | Rubric v1 | Rubric v2 | Status |
| --- | --- | --- | --- |
| curriculum | 90% (9 of 10) | unchanged | trusted |
| explanation | 75% (6 of 8) | 88% (7 of 8) | trusted |
| resources | 60% (6 of 10) | 100% (10 of 10) | trusted |

- **Owner's labels:** written in the sheet, then reviewed against the rubric; six were changed
  by the owner's decision (curriculum-01 1→3, curriculum-02 blank→5, curriculum-05 2→3,
  explanation-06 2→3, explanation-08 2→3, resources-01 5→4), and resources-06 5→2 after the
  judges' reason showed the picks do not teach controllers.
- **Remaining disagreements:**
  - curriculum-01: you 3, judge 5. The judge missed that controllers are absent;
  - explanation-06: you 3, judge 5. The judge still accepts claims that are only implied.

### Findings

- **The v1 resources judge marked picks against the learner's goal, not the topic.** It is the
  same mistake the picker made in 5f. For example, "Kubernetes basics" picks were scored 2
  for "no operator development". Qwen agreed with the owner on all three such cases.
- **The v1 explanation judge was lenient.** It returned "every claim is supported" for
  explanations with claims found in no passage.
- **Reason before score.** Structured output fills fields in order. v2 puts `reason` first, so
  the judge checks claims before it picks a number. Judge output tokens went from 400 to 800.
- **Labels describe answers, not cases.** Rerunning the agents makes new answers, so a new
  rubric must be measured with `--rejudge` on the saved answers. A first rerun was stopped
  for that reason.
- **Haiku allows 10 requests a minute on this account** (Service Quotas). The first run
  (`…df0ca06e`) was throttled into judge errors and agent fallbacks. Fixed for evaluation with
  judge retries (5, 10, 20, 40 s) and `--pace 12`. The real app has the same limit (6c, 6d).
- **Qwen ran out of turns** (`turn_limit`) on a plan in both runs (case 08, then case 04), and
  invented facts the passages do not hold (grounding 3.14).

### Defects found and fixed

- **`RetrievedChunk` built with the wrong field order:** the evaluation now uses keyword
  fields.
- **The judge errored under throttling:** it now retries with its own adaptive client.
- **Bash 3.2 with `set -u` failed on an empty array:** guarded in `run-evals.sh`.
- **The first labelling sheet showed only the answer:** reports now keep what the judge read,
  and the sheet shows the question, the answer, the cited passages and the scale, never the
  judge's score.
- **`--calibrate` was in AC-02 but not built:** added. It makes no model calls.

### Slice spend

- **Bedrock, agents under test:** about $0.77 over five runs (the throttled first run $0.22;
  Haiku full $0.33; the Haiku explanation rerun $0.14; Qwen $0.05 + $0.03), plus a stopped
  partial run of a few cents.
- **Judges:** about 156,000 Haiku and 84,000 Qwen tokens, about $0.23.
- **Total:** about $1.00, against the brief's $0.40. The throttled run, the reruns for
  calibration and the cost of Haiku explanations (about $0.017 per plan) explain the gap.

### Known limitations

- **28 labels, one owner:** v2 was tuned on the same labels it is checked against. New cases
  in a `v2` dataset should confirm it.
- **The judge is still lenient on implied claims** (explanation-06).
- **Small suites:** one case moves a mean by up to 0.6. Treat differences under 0.3 as noise.
- **Runs are not repeated:** model answers vary between runs, for example Haiku grounding was
  4.38 and then 4.25 under v1.
- **Recorded searches age:** the resources suite measures the picker on November 2026 results.
