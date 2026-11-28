# Slice 5e brief: any subject, with a generated curriculum

- **Status:** validated by the owner on 2026-11-22. Approved with D1 to D9 and option A.
- **Documents:**
  - `learning-brief.md` (approved);
  - `acceptance-criteria.md` (approved);
  - `test-plan.md`;
  - `implementation-evidence.md` and `learning-debrief.md`.

## Problem and user

- **User:** a learner whose subject is not one of the two curated ones.
- **The problem:** today they cannot plan it at all.
- **Outcome:** they type the subject and get a goal-shaped plan built from a validated,
  AI-generated curriculum. It is clearly labelled as generated and has no citations.

## Journey

- **Starts** when the learner chooses **Another subject…** and types a subject and a goal.
- **Ends** when they see the plan labelled "AI-generated topics, no approved course material",
  with the focus and path. They can then mark progress, ask for the next activity, revise and
  draft a study log, as for any plan.
- **Failure:** if no valid curriculum can be built in two attempts, the form says so and nothing
  is created.

## Scope

**In scope:**
- **Input:** the free-text subject, with its input rules.
- **Generation:** a curriculum generator (structured outputs, or Strands for Nova and gpt-oss)
  with code checks and one corrective retry.
- **Storage:** the curriculum in `META`, and `curriculum_for(plan)` wherever a curriculum is
  read.
- **Explanation:** an explainer without tools for generated plans.
- **UI:** "Another subject…", the generated label, and the generation details.
- **Offline:** a deterministic generator.

**Out of scope:**
- admin subjects as data (5g, renumbered from 5f on 2026-11-22);
- Guardrails (Slice 6);
- reuse or caching;
- editing generated topics;
- regenerating topics on a revision (D9).

## Where the data lives and moves

```mermaid
flowchart LR
    subgraph Browser
        UI["Plan form: Another subject"]
        PLAN["Plan page: AI-generated label, path, no sources"]
    end

    subgraph API["FastAPI on your machine"]
        EP["POST /plans with subject_name"]
        GEN["Curriculum generator (the plan's model)"]
        VAL["Checks in code"]
        FP["Focus picker and path (5d)"]
        EXP["Explainer, no tools"]
    end

    subgraph AWS
        BR["Bedrock"]
        DDB[("DynamoDB: META.curriculum and versions")]
    end

    UI -->|"1. subject_name, goal"| EP
    EP -->|"2. untrusted subject"| GEN
    GEN <-->|"3. structured output, at most 2 attempts"| BR
    GEN -->|"4. proposal"| VAL
    VAL -->|"5. one retry with errors"| GEN
    VAL -->|"6. valid curriculum"| FP
    FP -->|"7. path"| EXP
    EXP <-->|"8. explanations"| BR
    EP -->|"9. store"| DDB
    EP -->|"10. plan"| PLAN
```

| Learner action | API call | What it does |
| --- | --- | --- |
| Plan a typed subject | `POST /plans` `{subject_name, goal, ...}` | Generate, check, retry once, then focus, path and explain; `201`, or `422` with no plan |
| Revise | `POST /plans/{id}/revisions` | A new goal picks a new path through the stored topics, never regenerated; `422` if the body names a subject |
| Open, next activity, study log | existing endpoints | Use the plan's stored curriculum |

## Data ownership and persistence

- **On the plan:** `META.curriculum` holds:
  - `source: generated`;
  - `subject_name`;
  - `topics`, the whole list;
  - `generator_model`, `method` and `attempts`.
- **Lifetime:** owned by the plan's learner, kept as long as the plan.
- **Subject ID:** `generated-<uuid>`.

## Risks

1. **Small models break graph rules.** The retry and the `422` bound the damage; the evidence
   measures the retry rate per model.
2. **Inappropriate subjects are not refused until Guardrails (Slice 6).** Accepted for a
   single-owner app.
3. **Shallow topics.** A generated curriculum is only as good as the model, which is why the
   label says it is not approved material.
