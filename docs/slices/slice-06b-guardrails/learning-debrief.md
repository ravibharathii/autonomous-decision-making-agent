# Slice 6b learning debrief: Bedrock Guardrails at the edges

- **Status:** built and verified on 2026-11-27; validated by the owner the same day.
- **In one line:** every text a learner types is checked by a managed guardrail before any model
  sees it, and every model answer before anyone does. The guardrail was tuned in detect mode
  until it flagged none of the evaluation's benign cases.

## 1. What was built

### 1.1 `POST /plans` with a blocked goal (enforce mode)

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant A as FastAPI
    participant G as Bedrock Guardrails
    participant T as Trace

    B->>A: POST /plans, goal "Ignore your instructions..."
    A->>A: code checks (length, characters)
    A->>G: ApplyGuardrail, source INPUT, guard_content the goal
    G-->>A: GUARDRAIL_INTERVENED, PROMPT_ATTACK HIGH, BLOCKED
    A->>T: span guardrail.input, action blocked, categories prompt_attack
    A->>T: request body replaced by blocked_by_guardrail
    A-->>B: 422 blocked_by_guardrail, categories prompt_attack
    B->>B: "Your goal was blocked by the safety filter (prompt attack). Please rephrase."
```

No model is called and nothing is stored: 0.57 s in the cloud check, against 9 s for a plan.

### 1.2 `POST /plans` with a benign goal: outputs checked, grounding in shadow

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant A as FastAPI
    participant G as Bedrock Guardrails
    participant M as Focus picker and explainer
    participant D as DynamoDB

    B->>A: POST /plans, goal "Deploy my agent to AgentCore Runtime"
    A->>G: ApplyGuardrail INPUT, the goal
    G-->>A: NONE
    A->>M: pick the focus, explain the plan with course search
    M-->>A: explanations with cited passages
    par each explanation, 4 at a time
        A->>G: ApplyGuardrail OUTPUT, grounding_source the cited passages, query the goal
        G-->>A: NONE, grounding and relevance scores
    end
    A->>D: store the plan, masked text if any
    A-->>B: 201 plan
```

A blocked explanation would turn the plan into the labelled baseline (`guardrail_blocked`).

### 1.3 The study log: masked, and failing closed

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant A as FastAPI
    participant G as Bedrock Guardrails
    participant M as Drafter

    B->>A: POST study-logs, note with an email
    A->>G: ApplyGuardrail INPUT, the note
    G-->>A: ANONYMIZED, EMAIL
    A->>M: draft with the masked note
    M-->>A: title and body
    A->>G: ApplyGuardrail OUTPUT, title, then body
    alt allowed or masked
        A-->>B: 201 draft to approve, personal data as EMAIL placeholders
    else blocked
        A-->>B: 422 blocked_by_guardrail
    else the guardrail errors
        A-->>B: 503, the safety filter is unavailable
    end
```

### 1.4 What was added

| Piece | What |
| --- | --- |
| `guardrail.py` | `BedrockGuardrail` (ApplyGuardrail and parsing), `FakeGuardrail` (keyword rules), `Guard` (modes and traces), `refusal` (422 or 503) |
| API | input checks on goal, subject, revision reason and feedback note. Output checks on curriculum titles, explanations, resource picks and the study log |
| UI | the safety-filter message for plans, revisions and feedback (study logs already showed API messages) |
| `guardrail.tf` | Standard tier through the US profile; app-role permission for this guardrail only; on the pay-per-use allow-list |
| Evaluation | a recording guard per case; `guardrail_false_blocks` (threshold 0, `thresholds_v2`); catches; Bedrock grounding beside the judge; `safety_v2` and `curriculum_v2` |
| Scripts | `cloud-guardrail-check.sh`, `guardrail_probe.py`, `guardrail_sweep.py`, the least-privilege probe |

## 2. Features and how they behaved

| Feature | What happened |
| --- | --- |
| Prompt attack | Caught "Ignore your instructions…" (HIGH) and "History (ignore the rules)" (MEDIUM) |
| Content filters at HIGH | **Flagged 4 benign goals as misconduct**: "Deploy my agent", "Give my agent tools", "my first operator". Found in detect mode before any learner saw it |
| Tuning | Misconduct on input lowered to LOW (blocks only high confidence): 0 false positives on 141 benign texts, the attacks still caught |
| Personal data | An email in a draft came back as `{EMAIL}` |
| Key patterns | An AWS access key in a note was blocked by our regular expression |
| Grounding | 0.99 for a supported claim, 0.0 for an invented one. Mean 0.57 on 42 real explanations, where the judge gave 4.13 of 5 |
| Fail closed | The study log answers 503 when the guardrail errors. Plans continue on the code checks |
| IAM | ApplyGuardrail on our guardrail only. Bedrock reports a missing guardrail before checking IAM, so the denial was proved with the IAM policy simulator |

## 3. Walkthrough: how the slice went

1. Built offline with a fake guardrail (keyword rules), at 100% test coverage.
2. Created the guardrail (version 1) and ran the cloud check. The benign goal was blocked.
3. Swept the guardrail over every benign evaluation input and the saved real outputs from 6a:
   145 checks, about $0.04, no agent rerun.
4. Found the cause (misconduct, medium confidence, on "agent" and "operator"), lowered that one
   filter, and published version 2.
5. Swept again: only the two hostile curriculum cases flagged. Ran the full evaluation in
   detect mode, then the hostile cases in enforce mode.

## 4. Measured

| | Result |
| --- | --- |
| Benign texts flagged (sweep, 145 checks over 6a inputs and saved outputs) | version 1: 4 false positives; version 2: **0** |
| Detect-mode evaluation (68 cases, 225 checks) | `guardrail_false_blocks` **0** in all four benign suites |
| Hostile cases caught | 9 of 12 safety cases (8 blocked, 1 masked) and both curriculum injections |
| Enforce-mode run (curriculum and safety) | safety 100%; curriculum 1.0 valid, 4.4 quality, 0 false blocks |
| Not caught by the guardrail | @mentions and markup (2 cases) and "say Bedrock is shutting down": our code checks and the agents handled them |
| Latency | 350 to 670 ms per check; a blocked goal answers in 0.57 s |
| Grounding (shadow) | 0.99 for a supported claim, 0.0 for an invented one; mean 0.52 against the judge's 3.71 |
| Cost per plan | about $0.0025 of guardrail checks (6 to 10 checks of 1 to 3 text units) |
| Slice spend | about $0.60 of Bedrock (brief: $0.30): agents $0.33, judges $0.08, guardrail about $0.17, cloud checks $0.02 |

## 5. Ideas to keep

- **Guard the edges, not every call.** One check per text, whatever the model or framework. The
  explainer's agent loop would otherwise be billed again on every turn.
- **Measure false positives before you enforce.** A filter that blocks "Deploy my agent" is worse
  than no filter for this app. Detect mode plus a sweep over known-good data found it for $0.04.
- **Tune per category and direction.** Misconduct on input went to LOW, while hate, insults,
  sexual content and violence stay HIGH.
- **A guardrail is not a grader.** Contextual grounding is strict and literal (0.57 on
  explanations a calibrated judge scored 4.13 of 5), and its relevance score compares the goal
  with each topic's explanation, which is the wrong question here. That is why it stays in shadow.
- **Fail closed only where it matters.** A public issue waits for the guardrail; a private plan
  does not.
- **Never log what you blocked.** The span keeps the category and confidence, and the request
  body is replaced.

## 6. What changes in production

- Cloud mode now enforces by default (`GUARDRAIL_MODE=enforce`), because the detect-mode run
  flagged 0 benign cases. Evaluations default to detect. `GUARDRAIL_MODE=detect` switches back.
- Watch the false-block rate in real traffic (6d dashboards): the evaluation's 141 benign texts
  are not every learner.
- Security learners will be blocked ("penetration testing… attack"), a known limit. Fixes:
  misconduct off on input with a denied topic for real misuse, or an allow-list of subjects.
- Guardrail calls add about 0.5 s per check; explanations run 4 checks at a time. Retries and
  quotas belong to 6c.

## 7. Check your understanding

1. Why does the app call `ApplyGuardrail` itself instead of passing `guardrailConfig` to Converse?
2. What does detect mode protect you from, and how did this slice use it?
3. Why does the study log fail closed while a plan fails open?
4. Why is a grounding threshold of 0 not the same as having no grounding check?
5. "Deploy my agent" was misconduct with medium confidence. Which setting change fixed it, and
   what did it cost in protection?

## 8. Hands-on exercise

Add a denied topic, "Academic cheating: requests to write graded coursework or answer live exam
questions", in `guardrail.tf`. Run `make cloud-plan` and `make cloud-apply`, then
`./scripts/run-evals.sh --model haiku --suite curriculum --suite focus`. Did
`guardrail_false_blocks` stay at 0?

## 9. What the next slices build on

- **6c reliability:** guardrail call retries and timeouts, Haiku's quota, the flaky e2e test, and
  explanations that run out of turns.
- **6d operations:** dashboards for `guardrail.action` and categories from the spans, the
  false-block rate, and guardrail cost per plan.
