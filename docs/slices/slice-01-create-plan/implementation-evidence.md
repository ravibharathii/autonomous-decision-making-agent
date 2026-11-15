# Slice 1 implementation evidence

## TDD cycle 1: Create-plan API contract

- Date: 2026-11-15
- State: Red
- Test: `test_create_plan_returns_persistable_version_one_contract`
- Command: `uv run pytest tests/contract/test_create_plan.py -q`
- Expected behavior: `POST /plans` returns `201` with plan version 1, ordered curriculum activities, and a correlation identifier.
- Observed behavior: The empty FastAPI application returned `404 Not Found`.
- Interpretation: The test runs successfully and fails for the intended missing behavior. No create-plan endpoint or planning implementation exists yet.

## Completed implementation

- Date completed: 2026-11-15
- Frontend: Next.js form, loading/error states, rendered plan, and refresh recovery.
- API: FastAPI create/retrieve contracts, validation, CORS boundary, and correlation identifiers.
- Domain: deterministic topological curriculum ordering with invariant checks.
- Database: DynamoDB Local with one partition per plan, atomic transactional creation, conditional
  overwrite protection, and ordered reconstruction.
- Operations: Docker Compose, idempotent and local-only table bootstrap, interactive startup script,
  and a single full verification command.

## Final verification evidence

Command: `./scripts/verify-slice-01.sh`

- Backend: 18 tests passed.
- Backend coverage: 170/170 statements and 20/20 branches; total 100%.
- Backend lint: passed.
- Backend strict type checking: passed.
- Frontend: 9 component/API tests passed.
- Frontend coverage: 39/39 statements, 12/12 branches, 13/13 functions, and 39/39 lines;
  total 100%.
- Frontend lint and type checking: passed.
- Production Next.js build: passed.
- Dependency audit: zero known npm vulnerabilities.
- Chromium acceptance tests: 2 passed, covering creation, DynamoDB persistence, refresh recovery,
  and invalid browser input.

## Integration defects found and resolved

1. The first browser run found that the API allowed `localhost` but not the equivalent
   `127.0.0.1` development origin. The CORS policy now explicitly permits both, with an API test.
2. The first clean operator run found a race between Docker container startup and DynamoDB
   readiness. The local table bootstrap now retries bounded connection failures before failing.

## Known non-blocking dependency notice

FastAPI's current test client emits an upstream deprecation notice about the transition from
`httpx` to `httpx2`. It does not affect application runtime, test correctness, or the Slice 1
acceptance criteria.

## Change 2: Real subject selection with a second curriculum (Option B)

- Date: 2026-11-15
- Trigger: the owner reported that the disabled one-option subject dropdown looked broken and chose
  Option B, a second fully working curriculum, over a read-only field.
- Owner decisions: Azure AI Foundry with a branching prerequisite graph (AC-07), and the subject list
  served by `GET /subjects` so the UI never hard-codes subjects (AC-06).

### Baseline before the change

`./scripts/verify-slice-01.sh` exited 1. Every backend and frontend gate passed (18 backend tests,
9 frontend tests, 100% coverage, 0 vulnerabilities, build OK), but Playwright could not start
because ports 8000 and 3000 were held by an earlier `run-slice-01.sh` or Playwright session. The
owner approved stopping those processes.

### TDD red

- Backend: `uv run pytest tests/contract -q`: 2 failed, 9 passed.
  `GET /subjects` returned 404, and `POST /plans` for `azure-ai-foundry` returned 404 (unknown
  curriculum).
- Frontend: `npx vitest run`: 5 failed, 9 passed. `listSubjects` did not exist, and the page had
  no subject options, no subject line on the plan and no load-failure alert.
- Browser: the new Playwright test was written after the unit-level red/green cycle. Its own red
  run was not captured, because the stale servers blocked Playwright until the owner approved
  stopping them.

### Implementation

- Domain: `Curriculum.display_name`. The planner did not change.
- Configuration: `AZURE_AI_FOUNDRY` curriculum and `list_curricula()` in configuration order.
- API: `GET /subjects` returns `[{subject_id, display_name}]`.
- UI: an enabled subject `<select>` filled from the API (first subject preselected), the selected
  subject sent with `POST /plans`, the plan showing `Subject: <display name>` (falling back to the
  stored identifier), an accessible alert with submit disabled if subjects fail to load, and submit
  disabled when no subjects are configured. The subject-neutral headline and default goal no
  longer mention AgentCore.
- Persistence: unchanged. `subject_id` was already stored with each plan.

### Final verification

Command: `./scripts/verify-slice-01.sh` exit 0.

- Backend: ruff and mypy strict pass; 20 tests pass; 180/180 statements and 20/20 branches (100%).
- Frontend: lint, typecheck and `npm audit` (0 vulnerabilities) pass; 15 tests pass; 55/55
  statements, 22/22 branches, 21/21 functions, 54/54 lines (100%). Production build passes.
- Chromium: 3 tests pass against the real API and DynamoDB Local, including
  `plans and restores a learner-selected second subject`. That test checks the option list, the
  branching prerequisite order shown in the browser, and identical subject, order and request
  reference after a refresh.

### Known limitations

- Topic labels are derived from identifiers, so `azure-openai-models` shows as "Azure Openai
  Models". Curated topic display names are a backlog candidate.
- Curricula are still versionless Python configuration. Administrator-managed curricula belong
  to Slice 3.
