# Slice 3c brief: the first agentic loop

- Status: Validated by the owner on 2026-11-21.
- Learning brief: `learning-brief.md`. Acceptance criteria: `acceptance-criteria.md` (approved
  2026-11-17). Evidence: `implementation-evidence.md`. Debrief: `learning-debrief.md`.

## Outcome

When a learner creates a plan, the agent searches the subject's approved course material through
one tool, may search again, and explains each topic citing the passages it used. Code fixes the
subject, the result limit, the number of searches and model turns, and checks every citation
against what the search returned in that run. The plan shows each activity's sources.

## How to run

```bash
./scripts/run-app.sh --cloud            # or --local (Gemma 4) / no flag (fake explainer), $0
./scripts/seed-course-material.sh       # material for the agent to cite
./scripts/verify-slice-03c.sh           # offline gates
```
