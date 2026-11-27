# Slice 6a brief: evaluation sets and release thresholds

- **Status:** approved by the owner (2026-11-22), with D1 to D7; built and verified on
  2026-11-23, validated by the owner on 2026-11-27.
- **Documents:**
  - `learning-brief.md` and `acceptance-criteria.md` (approved);
  - `test-plan.md`;
  - `implementation-evidence.md` and `learning-debrief.md`.

## Problem and user

- **User:** the owner, changing prompts, models and limits.
- **The problem:** quality is known only from anecdotes. Nothing says whether a change made the
  focus pick, the curriculum, the explanations or the resource picks better or worse.
- **Outcome:** one command scores every agent on versioned cases, against thresholds, with cost
  and latency, and can block a release that makes things worse.

## Journey

- **Starts** when the owner runs `./scripts/run-evals.sh --model haiku`.
- **Ends** with a scorecard per suite (score, threshold, pass or fail, cost, latency) and a
  report in `backend/evals/results/` that can be compared with the last run.
- **Failure:** a case that errors is recorded as failed; the run continues. With `--gate`, a
  suite below its threshold makes the command exit non-zero.

## Scope

**In scope:**
- **Datasets:** five versioned suites, 66 cases.
- **Runner:** calls each agent directly; code checks; a model judge with rubrics; calibration
  against the owner's labels.
- **Reports and gate:** JSON and Markdown, versions recorded, thresholds, `--gate`.
- **Offline:** the harness on fakes in the offline gates.

**Out of scope:**
- fixing what it finds (6b, 6c);
- online evaluation of learner traffic;
- Langfuse scores;
- CI.

## Where the data lives and moves

```mermaid
flowchart LR
    subgraph Repo["Repository"]
        DS["Datasets, versioned"]
        LB["Owner labels"]
        RS["Reports"]
    end

    subgraph Runner["run-evals"]
        AG["Agents under test"]
        CK["Code checks"]
        JD["Judge"]
        GT["Thresholds and gate"]
    end

    BR["Bedrock and the Knowledge Base"]

    DS -->|"1. cases"| AG
    AG <-->|"2. model calls"| BR
    AG -->|"3. answers"| CK
    AG -->|"4. answers"| JD
    JD <-->|"5. rubric scoring"| BR
    LB -->|"6. agreement"| JD
    CK -->|"7. results"| GT
    JD -->|"8. scores"| GT
    GT -->|"9. report and exit code"| RS
```

| Who | Command | What it does |
| --- | --- | --- |
| Owner | `./scripts/run-evals.sh --model <model>` | Every suite on one model; a report |
| Owner | `… --suite <suite> --gate` | One suite; exit 1 below the threshold |
| Owner | `… --calibrate` | The judge's agreement with the owner's labels |
| Offline gates | `… --fake` | The harness at $0 |

## Data ownership and persistence

- **Datasets and labels:** files in the repository, written for the evaluation; no learner data.
- **Reports:** files in the repository, committed as evidence.

## Risks

1. **A biased judge:** calibration against the owner's labels, and a second judge when Haiku is
   under test.
2. **Overfitting the cases:** datasets are versioned; new failure cases go into a new version.
3. **Cost creep:** each run prints its cost; a full Haiku run is about $0.20.
