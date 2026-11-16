# AI handoff playbook

This file is the portable source of truth for any AI assistant working on this project. It is
written to be usable by Codex, Claude, Gemini, or another coding model without access to earlier
chat history.

## 1. Project mission

Build a real, portfolio-quality personalized study-planning agent while learning the AWS Bedrock
ecosystem and the repeatable process for delivering enterprise agentic systems.

The product must remain domain-neutral. A curriculum is replaceable configuration, so the same
system can support AWS Bedrock AgentCore, Azure AI Foundry, or another subject without rewriting
the planning core.

The learning objective is as important as the software. The AI assistant must explain meaningful
design decisions and leave the human owner responsible for product, risk, and release decisions.

## 2. Non-negotiable working rules

1. Deliver one small, end-to-end vertical slice at a time.
2. Every slice must be independently runnable and useful through the UI, API, domain, and database
   layers that it claims to include.
3. Do not begin the next slice until the owner validates the current slice.
4. Use test-driven development: demonstrate a failing behavior test, implement the minimum change,
   and keep the complete suite green while refactoring.
5. Maintain 100% statement, branch, function, and line coverage for handwritten executable Python
   and TypeScript. Coverage is a gate, not a substitute for meaningful assertions.
6. DynamoDB is the default authoritative database unless an Architecture Decision Record changes
   that decision.
7. Use Python for the backend and Strands when agent behavior is introduced.
8. Prefer deterministic behavior before probabilistic behavior. Keep deterministic policies,
   validation, authorization, and invariants outside the model.
9. Never hide failures with mocks at the acceptance boundary. Browser acceptance tests must exercise
   the real API and DynamoDB Local or the deployed AWS environment.
10. Never commit credentials, personal information, model prompts containing secrets, or generated
    environment files.
11. Explain what changed, why it changed, how it was verified, and what decision is required next.
12. Do not silently expand scope. Record new ideas in the backlog and finish the active slice first.

## 3. Human and AI responsibilities

### Human owner decides

- the learner problem and measurable outcome;
- slice priority and acceptance criteria;
- acceptable cost, latency, risk, and autonomy;
- which tools the agent may invoke and which actions need approval;
- whether evaluation evidence is sufficient for release;
- when to move to the next slice or revisit an earlier decision.

### AI assistant supports

- requirement discovery and ambiguity identification;
- architecture options and explicit trade-offs;
- test-first implementation and refactoring;
- threat, failure-mode, and observability analysis;
- reproducible verification evidence;
- documentation and handoff state.

The AI must not substitute its preference for a missing product or risk decision.

## 4. Slice lifecycle

Every slice follows the same sequence:

```text
Problem -> User journey -> Acceptance criteria -> Risks -> Tests fail
        -> Minimal implementation -> Tests pass -> Real browser proof
        -> Security/cost/operations checks -> Evidence -> Human validation
```

### Definition of Ready

A slice may begin only when it has:

- one primary user and one concrete outcome;
- an observable start and end to the user journey;
- explicit in-scope and out-of-scope statements;
- numbered acceptance criteria, including failure behavior;
- data ownership and persistence decisions;
- security, privacy, cost, and observability considerations;
- a test plan for unit, contract, integration, and browser layers as applicable.

### Definition of Done

A slice is done only when:

- every acceptance criterion is mapped to an automated test or documented manual proof;
- the claimed vertical journey runs against real in-scope components;
- executable application code has 100% statement, branch, function, and line coverage;
- lint, strict type checks, dependency audit, and production build pass;
- invalid input and important failure paths are verified;
- correlation and diagnostic information exist without leaking secrets;
- startup and verification instructions work from the repository root;
- implementation evidence records commands, results, defects found, and remaining limitations;
- the owner has validated the behavior before the next slice starts.

## 5. Required slice artifacts

Create these files under `docs/slices/<slice-id>/` before implementation:

```text
brief.md                   problem, user, journey, scope, decisions
acceptance-criteria.md     numbered Given/When/Then outcomes
test-plan.md               test pyramid, failure cases, quality gates
implementation-evidence.md commands, results, defects, limitations
```

If a decision changes the system beyond one slice, add an ADR under `docs/decisions/`.

## 6. Current verified state

### Slice 1 — deterministic study-plan creation: validated by the owner on 2026-11-15

The working journey is:

```text
Browser -> Next.js form -> FastAPI -> deterministic prerequisite planner
                                      -> DynamoDB Local
Browser refresh -> FastAPI GET ------> DynamoDB Local -> same plan
```

Verified evidence as of 2026-11-15:

- 20 backend tests pass with 100% statement and branch coverage.
- 15 frontend tests pass with 100% statement, branch, function, and line coverage.
- 3 Chromium acceptance tests pass against the real API and DynamoDB Local (AWS and Azure journeys).
- Backend lint and strict type checking pass.
- Frontend lint, strict type checking, dependency audit, and production build pass.
- npm reports zero known vulnerabilities.
- `./scripts/verify-slice-01.sh` passes as one complete command.

Deliberately absent from Slice 1:

- Strands and model invocation;
- Bedrock or AgentCore cloud resources;
- knowledge ingestion or RAG;
- agent memory, MCP tools, external actions, Terraform, or Amplify hosting.

### Resolved owner decision (2026-11-15)

The disabled one-option subject dropdown looked broken. The owner chose Option B: Azure AI Foundry
is a second fully working curriculum (with branching prerequisites), the UI loads subjects from
`GET /subjects`, and the learner can plan either subject end to end. See AC-06, AC-07 and
"Change 2" in `implementation-evidence.md`. Verified on 2026-11-15: 20 backend tests, 15 frontend
tests and 3 Chromium tests, all with 100% coverage. The owner validated Slice 1 in the browser on
2026-11-15 (commit `72446f3`, branch `slice-01-create-plan`).

### Slice 2 — Strands planning agent: validated by the owner on 2026-11-15

A Strands agent explains each topic of the deterministic plan and gives it a 1–10 weight; code
turns weights into minutes that sum exactly to the learner's budget. Wrong topics, schema
failures, output-limit hits, model errors and timeouts fall back to the labelled baseline with a
recorded reason. Switch providers with `./scripts/run-slice-02.sh [--fake|--local|--cloud]`
(local default `gemma4:latest`; cloud needs `BEDROCK_MODEL_ID`, proven with
`us.anthropic.claude-haiku-4-5-20251001-v1:0` in us-east-2).

Final verification on 2026-11-15, `./scripts/verify-slice-02.sh` exit 0: 62 backend tests
(397/397 statements, 52/52 branches), 19 frontend tests (100% on all four measures), lint, strict
types, 0 npm vulnerabilities, production build, 5 Chromium tests. The opt-in real-model browser
test passed against Ollama and Bedrock. Evidence:
`docs/slices/slice-02-strands-planning-agent/implementation-evidence.md`.

Next: Slice 3 (administrator-managed course material). Its acceptance criteria must be agreed
before work starts.

## 7. Planned vertical-slice roadmap

This roadmap is directional. Acceptance criteria must be agreed before each slice begins.

### Slice 2 — local Strands planning agent

The learner submits the same request and receives a schema-valid plan created through a Strands
agent. Retain deterministic prerequisite validation and persistence. Capture model, prompt version,
latency, token usage, and fallback behavior. Compare the result with the Slice 1 baseline.

### Slice 3 — administrator-managed course material

A course administrator registers a subject and approved official sources. The system ingests,
versions, validates, and retrieves grounded material. A learner's plan cites its sources. Keep the
provider adapter generic so AWS and Azure curricula use the same ingestion contract.

### Slice 4 — learner progress and plan revision

The learner marks progress, asks for a revision, and receives a new immutable plan version. Preserve
history and explain what changed. Introduce bounded short-term agent memory only when its ownership,
retention, deletion, and failure semantics are agreed.

Owner decision (2026-11-15): Slice 4 also covers listing and reopening a learner's saved plans
and their versions. Today only the most recent plan is restored (via `activePlanId` in browser
storage), and other plans are reachable only by ID through `GET /plans/{plan_id}`. Before
authentication (Slice 8), a learner can only be identified by an anonymous browser-held ID, which
is not access control. The new "plans by learner" access pattern justifies its DynamoDB index
under ADR 0001, and both the index and the anonymous ID belong in Slice 4's acceptance criteria.

### Slice 5 — bounded MCP tool invocation

The agent discovers and invokes approved tools through a narrow contract. Start with a read-only
tool. Add an external write, such as a calendar event, only with explicit human approval,
idempotency, least privilege, and an audit trail.

### Slice 6 — agent quality, safety, operations, and FinOps

Create versioned evaluation datasets and release thresholds for correctness, grounding, tool choice,
safety, latency, and cost. Add traces, metrics, dashboards, alerts, prompt/context/harness versioning,
and model-cost attribution.

### Slice 7 — AWS infrastructure and AgentCore deployment

Provision isolated AWS resources with Terraform, least-privilege IAM, encryption, logging, budgets,
and environment separation. Deploy the tested agent to Bedrock AgentCore and repeat the same
contract and acceptance journey remotely.

### Slice 8 — hosted portfolio release

Host the frontend, connect authenticated users to the deployed backend, run release and rollback
checks, document architecture and operating cost, and publish sanitized portfolio evidence.

## 8. Agent engineering boundaries

### Prompt engineering

- Store prompts as versioned artifacts rather than inline strings scattered through code.
- Define role, objective, constraints, expected schema, tool policy, and refusal behavior.
- Test prompts against a fixed evaluation dataset before changing the production version.

### Context engineering

- Include only information needed for the current decision.
- Record the source, version, trust level, and retrieval reason for supplied context.
- Separate administrator-approved course content from untrusted learner input.
- Measure context size, relevance, truncation, latency, and cost.

### Harness engineering

- Treat the model as one component inside deterministic controls.
- Validate all inputs and structured outputs.
- Bound loops, retries, time, tokens, cost, and tool permissions.
- Require idempotency and approval for external side effects.
- Preserve traceability across UI, API, agent, tools, and persistence.

## 9. Session startup protocol for any LLM

At the beginning of a working session, the assistant must:

1. Read this file, `README.md`, the active slice documents, applicable ADRs, and repository-specific
   instructions.
2. Inspect the working tree and preserve unrelated or user-owned changes.
3. Run or inspect the active slice verification command before assuming the current state.
4. State the active slice, the last verified state, and the single next action.
5. Ask for a decision only when it materially changes behavior, risk, cost, or scope.
6. Implement only the approved slice and update its evidence before stopping.

## 10. Reusable prompt for Claude, Gemini, Codex, or another LLM

Copy this prompt into a new AI session and attach or provide access to the repository:

```text
You are continuing the Personalized Study Planning Agent project.

Repository:
/Users/raviramamoorthy/Documents/learning/30 Agents/01-autonomous-decision-making-agent

First read AI_HANDOFF.md completely, then README.md, the active slice documents under docs/slices,
the ADRs under docs/decisions, and any repository instructions. Treat those files as the source of
truth rather than relying on prior chat memory.

Inspect the working tree without overwriting unrelated changes. Report:
1. the current verified slice,
2. any open human decision,
3. the exact next smallest action,
4. which acceptance test will prove that action.

Use Python for the backend, Strands for agent behavior, and DynamoDB as the default authoritative
database. Work test-first and require 100% statement, branch, function, and line coverage for
handwritten executable code. Every deliverable must be a working vertical slice. Do not begin a new
slice or expand scope until I approve it. Explain important decisions in plain language and update
implementation-evidence.md with actual commands and results.
```

## 11. End-of-session handoff

Before ending, every assistant must record:

- files changed and why;
- tests and commands run, with exact results;
- acceptance criteria completed or still failing;
- defects discovered and how they were resolved;
- open decisions, risks, and known limitations;
- the next smallest recommended action;
- whether changes were committed or pushed.

Never claim a slice is complete based only on unit tests or code coverage.
