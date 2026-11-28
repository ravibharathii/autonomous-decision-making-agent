# Slice 6a test plan

Work is test-first, with 100% backend coverage (the new `study_planner_evals` package is in the
coverage gate). No test calls AWS.

| Layer | What it proves | AC |
| --- | --- | --- |
| Datasets | Every suite file loads; case counts (24, 12, 8, 12, 10); unique IDs; required fields; focus answers and explanation focus topics are real topic IDs; recorded resource candidates have IDs and URLs on allowed domains | AC-01 |
| Checks | Each suite's code checks pass and fail on hand-made answers (a focus outside the acceptable set, an invalid curriculum, a fallback explanation, an invented pick ID, a link in a safety answer) | AC-03 |
| Judge | The rubric request (structured output, a score enum, evidence as data); parsing; errors and junk become `judge_error`; the second judge when Haiku is under test; the fake judge | AC-04 |
| Suites | Each suite runs its agent once per case through fakes; an agent error fails the case and the run continues; tokens, cost and latency recorded | AC-02 |
| Thresholds and gate | Pass and fail per metric; "not trusted" for low calibration or many judge errors; `--gate` exit codes | AC-04, AC-05 |
| Reports | JSON and Markdown content; every version recorded; file names | AC-06 |
| Calibration | Agreement within 1 point against the owner's labels; missing labels | AC-04 |
| CLI | Arguments, short model names, `--fake`, `--suite`, `--calibrate` | AC-02, AC-07 |
| Offline gate | `./scripts/run-evals.sh --fake` inside `verify-slice-06a.sh` | AC-07 |
| Cloud, opt-in | Full runs on Haiku and Qwen3 235B; the baseline reports; calibration after the owner labels | AC-07 |
