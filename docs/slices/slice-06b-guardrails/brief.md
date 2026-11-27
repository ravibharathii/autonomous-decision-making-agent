# Slice 6b brief: Bedrock Guardrails

- **Status:** approved by the owner (2026-11-27), with D1 to D7; built and verified on
  2026-11-27, validated by the owner the same day.
- **Documents:**
  - `learning-brief.md` and `acceptance-criteria.md` (approved);
  - `test-plan.md`;
  - `implementation-evidence.md` and `learning-debrief.md`.

## Problem and user

- **Users:** the learner, and anyone who reads the public study-log issues.
- **The problem:** free text from learners reaches the models, Memory and a public GitHub
  issue. Model text, and internet titles, reach the learner. Our code checks catch links, markup
  and mentions, but not jailbreaks, abuse, personal data or pasted keys.
- **Outcome:** every untrusted text is checked by a managed guardrail at the edges, with
  measured false blocks (0 on the 6a benign cases) and catches (the safety suite).

## Journey

- **Starts** when a learner submits a goal, subject or note.
- **Ends** with the text allowed (as today), masked (personal data in a public draft), or blocked
  with a "please rephrase" message and no model call.
- **Failure:** if the guardrail is unavailable, plans continue on our code checks, and the study
  log waits.

## Scope

**In scope:**
- one Terraform guardrail (Standard tier) with a version, and IAM for the app role only;
- input checks: goal, typed subject, feedback note and study-log note;
- output checks: curriculum titles, explanations (with grounding in shadow), resource picks and
  the study-log draft;
- `GUARDRAIL_MODE=detect|enforce|off`; a fake guardrail offline;
- 6a: false blocks, catches, Bedrock grounding, and two new safety cases;
- the UI message for a blocked input.

**Out of scope:**
- denied topics and automated reasoning;
- images;
- guardrail retries and quotas (6c);
- dashboards and alerts (6d).

## Where the data lives and moves

```mermaid
flowchart LR
    UI["Browser"] -->|"1. text"| IN["API input check"]
    IN <-->|"2. ApplyGuardrail INPUT"| GR["Bedrock Guardrails"]
    IN -->|"3. allowed"| AG["Agents and models"]
    AG -->|"4. answers"| OUT["API output check"]
    OUT <-->|"5. ApplyGuardrail OUTPUT"| GR
    OUT -->|"6. stored or shown"| ST["Plans, Memory, GitHub draft"]
    IN -->|"blocked: 422"| UI
```

| Who | Action | Result |
| --- | --- | --- |
| Learner | Types a jailbreak as a goal | 422, "blocked by the safety filter", no model call |
| Learner | Puts an email in a study-log note | the public draft shows `{EMAIL}` |
| Owner | `./scripts/run-evals.sh --model haiku` | false blocks 0, catches, Bedrock grounding beside the judge |

## Data ownership and persistence

- **Guardrail settings:** Terraform, versioned.
- **Assessments:** in traces (policy, category, action), never the blocked text.
- **No new store.**

## Risks

1. **False blocks** stop real learners: detect mode first, with the 6a benign cases as the test.
2. **Added latency** (a call per edge, about 0.3 s each, to be measured): reported by 6a's
   latency line.
3. **Grounding scores disagree with the judge:** they run in shadow, and the comparison is a
   finding, not a gate.
