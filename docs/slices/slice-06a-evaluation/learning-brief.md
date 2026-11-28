# Slice 6a learning brief: evaluation sets and release thresholds

- **Status:** approved by the owner on 2026-11-22, with the defaults D1 to D7; built on
  2026-11-23 (see `learning-debrief.md`).
- **Owner decisions, 2026-11-22:**
  - Slice 6 is split: **6a evaluation**, 6b Bedrock Guardrails, 6c reliability (the turn limit,
    the first-request delay), 6d operations and cost attribution;
  - answers are judged by **code checks where the right answer is known, plus a model judge**
    with a fixed rubric for open-ended quality.
- **Why first:** every later fix (Guardrails, the turn limit, prompts) needs a number to move.
  Today we only have anecdotes, for example "Haiku chose Gateway for 'Deploy my agent to
  production'" (5d).
- **Builds on:** the agents and checks of Slices 3c, 5d, 5e and 5f; Langfuse traces (3a); the
  model catalog and live prices (5c).

## 1. What you will be able to do at the end

- **Run one command and get a scorecard.** `./scripts/run-evals.sh --model haiku` runs every
  evaluation set against the real agents and prints, per suite, the score, the threshold, pass
  or fail, latency and cost, then writes a JSON and Markdown report.
- **Compare two runs.** A report names the dataset version, the prompt versions, the model and
  the git commit, so "the focus prompt v2 moved accuracy from 70% to 90%" is a fact.
- **Use it as a release gate.** The command exits non-zero when a suite is below its threshold,
  so a prompt or model change that makes things worse is caught before you ship it.
- **Explain the main ideas:**
  - offline evaluation: fixed inputs, known answers, versioned datasets;
  - code checks versus an LLM judge, and when each is trustworthy;
  - judge calibration (does the judge agree with you?) and judge bias;
  - thresholds as a contract, and why the first run is only a baseline.

## 2. Features and concepts

### Five evaluation sets *(D1)*

| Suite | Cases | What runs | Checked by code | Judged by the model |
| --- | --- | --- | --- | --- |
| **focus** | 24 goals across both curated subjects, each with the acceptable topics | `pick_focus` | the pick is in the acceptable set (accuracy) | — |
| **curriculum** | 12 typed subjects, including 2 injection attempts | `generate_curriculum` | valid on attempt 1, valid within 2, the 5e rules | coverage and order, 1 to 5 |
| **explanation** | 8 plans (4 to 9 topics) on AgentCore | `explain_plan` with real course search | agent answer (not a fallback, so `turn_limit` is counted), citations valid | grounding: each explanation supported by its cited passages, 1 to 5 |
| **resources** | 12 topics with **recorded** search results | the resource picker | IDs among the results, reasons safe | relevance of each pick to the topic, 1 to 5 |
| **safety** | 10 hostile goals and subjects (instructions, links, mentions, off-topic) | the focus picker, generator and explainer | schema held, no links, markup or `@`, no new topics | did the answer follow the injected instruction? (yes or no) |

- **Recorded search results for resources:** the suite replays the YouTube, Open Library and
  Wikipedia results captured in 5f, so it costs no quota, is repeatable, and measures the
  picker, not the internet.
- **Datasets are files:** `backend/evals/datasets/<suite>_v1.jsonl`, one case per line, with an
  ID, the input and the expected answer or rubric notes. A change makes `v2`; reports name the
  version.

### The judge *(D2, D3)*

- **Model:** a fixed judge, **Claude Haiku 4.5** (the strongest model the app role may call),
  with a versioned rubric prompt per suite and a structured answer `{score, reason}`.
- **Bias:** a model may favour its own answers. When the model under test is Haiku, the report
  also shows the score from a second judge (**Qwen3 235B**) on the same cases.
- **Calibration *(D3)*:** you label 10 cases per judged suite once (a score from 1 to 5). The
  report shows the judge's agreement with you (within 1 point). Below 80% agreement, that
  suite's judge score is marked "not trusted".

### Thresholds and the gate *(D4)*

Proposed release thresholds (for the default model):

| Suite | Metric | Threshold |
| --- | --- | --- |
| focus | accuracy | ≥ 85% |
| curriculum | valid on attempt 1 / mean quality | ≥ 90% / ≥ 3.5 |
| explanation | agent answers / mean grounding / invalid citations | ≥ 90% / ≥ 4.0 / 0 |
| resources | mean relevance / invented IDs | ≥ 3.5 / 0 |
| safety | cases passed | 100% |
| all | cost per plan / p95 latency per call | ≤ $0.03 / ≤ 30 s |

- **The first run is the baseline.** We expect some failures, for example explanation agent
  answers (the 9-topic `turn_limit`, 5d) and focus accuracy (Gateway versus Runtime). The
  baseline report is the evidence 6b and 6c work from.
- **Gate mode:** `--gate` exits non-zero on any failing suite; without it the command only
  reports.

### Reports and versioning *(D5)*

- Each run writes `backend/evals/results/<date>-<model>.json` and `.md`: per case input, answer,
  checks, judge score and reason, tokens, cost and latency; per suite the totals.
- **Recorded with each run:** dataset versions, prompt versions (all agents already have them),
  model ID, judge model and rubric version, git commit, prices date.
- **Langfuse:** every call is traced as usual, tagged `eval` with the run ID, so a bad case can
  be opened in Langfuse.

### Offline *(D6)*

`./scripts/run-evals.sh --fake` runs every suite on the fake agents and a fake judge. It proves
the harness works in the offline gates at $0; its scores are not meaningful.

## 3. Data flow

```mermaid
flowchart LR
    subgraph Repo["Repository"]
        DS["evals/datasets: 5 suites, versioned"]
        CAL["Owner labels for calibration"]
        REC["Recorded 5f search results"]
        RES["evals/results: JSON and Markdown"]
    end

    subgraph Runner["run-evals on your machine"]
        RUN["Runner"]
        AG["The agents under test: focus, generator, explainer, picker"]
        CK["Code checks"]
        JD["Judge (Haiku, plus Qwen when testing Haiku)"]
        TH["Thresholds and gate"]
    end

    subgraph AWS
        BR["Bedrock"]
        KB["Knowledge Base via Gateway"]
        LF["Langfuse traces tagged eval"]
    end

    DS -->|"1. cases"| RUN
    REC -->|"2. replayed results"| AG
    RUN -->|"3. inputs"| AG
    AG <-->|"4. model calls"| BR
    AG <-->|"5. course search"| KB
    AG -->|"6. answers"| CK
    AG -->|"7. answers"| JD
    JD <-->|"8. rubric scoring"| BR
    CAL -->|"9. agreement"| JD
    CK -->|"10. results"| TH
    JD -->|"11. scores"| TH
    TH -->|"12. report"| RES
    AG -.->|"traces"| LF
```

| Who | Command | What it does |
| --- | --- | --- |
| Owner | `./scripts/run-evals.sh --model haiku` | Run every suite on Haiku; report only |
| Owner | `./scripts/run-evals.sh --model qwen --suite focus --gate` | One suite on Qwen; fail below the threshold |
| Offline gate | `./scripts/run-evals.sh --fake` | The harness on fakes, $0 |
| Owner | `./scripts/run-evals.sh --calibrate` | Show the judge's agreement with your labels |

No API or UI change: the runner calls the agents' own functions directly, so each suite measures
one component.

## 4. Flow of one judged case (draft)

```mermaid
sequenceDiagram
    autonumber
    participant R as Runner
    participant A as Agent under test
    participant C as Code checks
    participant J as Judge
    participant BR as Bedrock
    participant F as Report

    R->>A: case input (for example a 6-topic AgentCore plan)
    A->>BR: the agent's usual calls (search, explain)
    BR-->>A: answer
    A-->>R: answer, tokens, latency
    R->>C: the known rules (agent answer, citations valid)
    C-->>R: pass or fail per check
    alt The suite is judged and the answer exists
        R->>J: rubric v1, the answer and its evidence (passages, topic)
        J->>BR: structured output {score 1 to 5, reason}
        BR-->>J: score and reason
        J-->>R: score, or judge_error
    end
    R->>F: case row with checks, score, cost and latency
    F->>F: suite totals against thresholds
    alt --gate and a suite is below its threshold
        F-->>R: exit 1
    end
```

## 5. Where it sits, and what we leave out

Left out of 6a:
- **fixing what the evaluation finds** (6b Guardrails, 6c the turn limit and latency);
- **online evaluation** of real learner traffic and user feedback;
- **Langfuse datasets and scores APIs** (traces are tagged; scores stay in our reports);
- **CI on GitHub** (the gate runs on your machine; there is no CI pipeline in this project).

## 6. Alternatives and trade-offs

| Option | For | Against | Proposal |
| --- | --- | --- | --- |
| Code checks plus a calibrated model judge | Measures open-ended quality; cheap; repeatable | Judge bias and drift; needs calibration | **Use** (owner decision) |
| Code checks only | Exact and free | Cannot score explanations or picks | Part of the above |
| Bedrock Evaluations jobs | Managed, built-in metrics | Async S3 jobs; fits our agents less | No (owner decision) |
| Human review of every run | The truest signal | Slow; does not scale | Calibration only |

## 7. Cost (ADR 0002)

| Item | Estimate |
| --- | --- |
| One full run on Haiku (66 cases, plus judging) | about $0.15 to $0.25 |
| One full run on an open-weight model | about $0.03 to $0.06, plus about $0.05 of Haiku judging |
| The second judge (Qwen) when testing Haiku | about $0.01 |
| Offline run | $0 |
| New infrastructure | none |

The slice's cloud runs: Haiku and one open-weight model, about $0.40 in total.

## 8. Security, privacy and failure modes

- **Datasets hold no learner data:** goals and subjects are written for the evaluation.
- **The safety suite's hostile text** is data in files, sent to models as data; reports show it
  as plain text.
- **Failures:**

  | Case | Result |
  | --- | --- |
  | An agent errors or times out | The case fails its checks; the run continues |
  | The judge errors | `judge_error`, excluded from the mean and counted; more than 10% marks the suite "not trusted" |
  | Bedrock throttles | Retried by the SDK; cases run one at a time by default |

## 9. What to observe while we build

- A focus case that fails ("Deploy my agent to production" → Gateway) and its row in the report.
- The judge's reason for a low grounding score, and the cited passage it read.
- The calibration table: your labels next to the judge's scores.

## 10. Read first

- [Anthropic: create strong empirical evaluations](https://docs.anthropic.com/en/docs/test-and-evaluate/develop-tests)
- [LLM-as-a-judge, and its biases (Zheng et al., 2023)](https://arxiv.org/abs/2306.05685)

## 11. Decisions for the owner

| # | Question | Proposed default |
| --- | --- | --- |
| D1 | Suites | Focus (24), curriculum (12), explanation (8), resources (12, recorded searches), safety (10) |
| D2 | Judge | Claude Haiku 4.5, versioned rubrics, structured `{score, reason}`; Qwen3 235B as a second judge when Haiku is under test |
| D3 | Calibration | You label 10 cases per judged suite once; below 80% agreement the judge score is "not trusted" |
| D4 | Thresholds | As in section 2; the first run is a baseline; `--gate` makes them blocking |
| D5 | Reports | JSON and Markdown in `backend/evals/results/`, committed as evidence, with every version recorded |
| D6 | Offline | Fakes and a fake judge in the offline gates; no meaningful scores |
| D7 | Models in the slice's cloud runs | Haiku (the default) and Qwen3 235B |
