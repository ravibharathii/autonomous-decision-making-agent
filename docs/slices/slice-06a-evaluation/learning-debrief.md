# Slice 6a learning debrief: evaluation sets and release thresholds

- **Status:** built and verified on 2026-11-23; validated by the owner on 2026-11-27.
- **In one line:** one command now scores every agent on 66 fixed cases, with a judge you have
  checked against your own scores, and can block a release that makes things worse.

## 1. What was built

No API or UI changed. The evaluation is a command that calls the agents' own functions.

### 1.1 `./scripts/run-evals.sh --model haiku`: an evaluation run

```mermaid
sequenceDiagram
    autonumber
    participant O as Owner
    participant S as run-evals.sh
    participant R as Runner
    participant A as Agent under test
    participant J as Judges Haiku and Qwen
    participant BR as Bedrock
    participant F as evals/results

    O->>S: run-evals.sh --model haiku
    S->>S: assume the app role, set the cloud settings
    S->>R: python -m study_planner_evals --pace 12
    loop each case of each suite, 12 s apart
        R->>A: the case input
        A->>BR: the agent's usual calls
        BR-->>A: answer and tokens
        A-->>R: answer, tokens, latency
        R->>R: code checks
        alt the suite is judged and the answer is an agent answer
            R->>J: rubric and evidence as data
            J->>BR: structured output, reason then score
            BR-->>J: reason and score
            J-->>R: verdict, or judge_error
        end
    end
    R->>R: suite metrics, thresholds, calibration with the owner's labels
    R->>F: JSON with evidence, and Markdown
    R-->>O: scorecard, exit 1 only with --gate and a failing suite
```

### 1.2 `--calibrate`: does the judge agree with you?

```mermaid
sequenceDiagram
    autonumber
    participant O as Owner
    participant R as Runner
    participant L as labels files
    participant F as Saved reports

    O->>R: run-evals.sh --calibrate report A, report B
    R->>F: read the reports
    R->>R: per judged suite, take the newest report that judged it
    R->>L: read the owner's scores
    R->>R: compare, within 1 point counts as agreement
    R-->>O: table, and trusted at 80 percent or more
```

No AWS role and no model call: it costs $0.

### 1.3 `--rejudge`: a new rubric on the same answers

```mermaid
sequenceDiagram
    autonumber
    participant O as Owner
    participant R as Runner
    participant F as Saved reports
    participant J as Judges
    participant BR as Bedrock

    O->>R: run-evals.sh --rejudge reports --suite resources
    R->>F: the saved answers and what the judge read
    R->>R: rebuild evidence from the dataset for older reports
    loop each judged case, paced
        R->>J: current rubric and the same evidence
        J->>BR: structured output
        BR-->>J: verdict
    end
    R->>F: a new report with rejudged_from, answers and costs kept
```

The agents do not run again. That matters because your labels describe particular answers.

## 2. Features and how they behaved

| Feature | What happened |
| --- | --- |
| Code checks | Exact and free. Caught Qwen's `turn_limit` and missed focus picks with no judge involved |
| Model judge v1 | Agreed with you on curriculum (90%), but not on explanation (75%) or resources (60%) |
| Second judge | Showed the bias: Qwen sided with you where Haiku marked picks against the goal |
| Calibration | Turned two "pass" numbers that nobody had checked into "not trusted", until the rubrics were fixed |
| Rubric v2 | Resources: judge against the topic. Explanation: check every claim, reason first. Agreement 100% and 88% |
| Gate | `--gate` exits 1. The fake run proves both exit codes in the offline gates |
| Pacing | 12 s between cases stays under Haiku's 10 requests a minute |

## 3. Walkthrough: what you did

1. Ran Haiku and Qwen over all 66 cases (the baselines).
2. Scored 28 answers yourself, from a sheet that hid the judge's scores.
3. Calibration: the judge was not trusted on two suites.
4. Read the judge's reasons, found two different faults, and fixed the marking guide, not the
   agents.
5. Re-judged the same answers, and the judge became trusted on all three suites.

## 4. Measured

| | Haiku (default) | Qwen3 235B |
| --- | --- | --- |
| Lines passed | 11 of 11 | 8 of 11 |
| Focus accuracy | 0.917 | 0.792 |
| Grounding (judge v2) | 4.13 | 3.14 |
| Resource relevance (judge v2) | 4.17 | 4.08 |
| Cost per plan | $0.0205 | $0.004 |
| p95 latency | 8.6 s | 12.7 s |

- **Judge agreement with you:** curriculum 90%, explanation 88%, resources 100%.
- **Slice spend:** about $1.00 of Bedrock.

## 5. Ideas to keep

- **The first run is a baseline, not a verdict.** A number only means something next to the
  next run with the same dataset, rubric and judge versions. That's why every report records
  them.
- **Use code where the answer is known, and a judge only where it's not.** Code checks never
  drift. A judge needs a rubric, a structured answer and calibration.
- **Calibrate before you trust.** An unchecked judge turned out to be both too harsh
  (resources) and too lenient (explanations).
- **Fix the measurement before the thing measured.** Changing the agents to please a
  miscalibrated judge would have made them worse.
- **Reason, then score.** The order of fields in structured output is the order of thinking.
- **Labels belong to answers.** Changing the rubric means re-judging the saved answers, not
  rerunning the agents.
- **Overfitting risk:** v2 was tuned on the same 28 labels. New cases should confirm it.

## 6. What changes in production

- Run the gate before every prompt or model change (`--gate`). Here it runs on your machine,
  because this project has no CI.
- Online evaluation of real traffic (sampled traces judged later, plus user feedback) is the
  next level. It is left out of 6a.
- The Haiku quota (10 requests a minute) is a real capacity limit for the app, not only for
  evaluation (6c, 6d).

## 7. Check your understanding

1. Why does focus need no judge, while explanations do?
2. Resources agreement went from 60% to 100% without changing the picker. What changed?
3. Why would rerunning the agents after a rubric change break the calibration?
4. Qwen costs a fifth of Haiku. Which three lines would you need to fix before switching?
5. Why does the score come after the reason in the v2 schema?

## 8. Hands-on exercise

Write `focus_picker_v2` (for example a rule for "deploy" goals → Runtime), then run
`./scripts/run-evals.sh --model haiku --suite focus --gate` and compare its accuracy with
0.917. Is the difference larger than one case (0.04)?

## 9. What the next slices build on

- **6b Guardrails:** the safety suite (10 cases, 100% today) proves Guardrails don't break
  anything, and catches what they block.
- **6c reliability:** explanation agent answers (Qwen `turn_limit`), the Haiku quota, and the
  flaky next-activity e2e test.
- **6d operations and FinOps:** cost per plan and p95 latency now come from a repeatable run.
