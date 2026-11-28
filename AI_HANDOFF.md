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

The learning objective is as important as the software. The primary purpose is for the owner to
learn AWS Bedrock and Bedrock AgentCore features by building and deploying them in AWS. The AI
assistant must teach before and after every slice (section 4.1), explain meaningful design
decisions, and leave the human owner responsible for product, risk, and release decisions.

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
   that decision. Cloud infrastructure is pay-per-use only and provisioned per slice (ADR 0002).
7. Use Python for the backend and Strands when agent behavior is introduced.
8. Prefer deterministic behavior before probabilistic behavior. Keep deterministic policies,
   validation, authorization, and invariants outside the model.
9. Never hide failures with mocks at the acceptance boundary. Browser acceptance tests must exercise
   the real API and DynamoDB Local or the deployed AWS environment.
10. Never commit credentials, personal information, model prompts containing secrets, or generated
    environment files.
11. Explain what changed, why it changed, how it was verified, and what decision is required next.
12. Do not silently expand scope. Record new ideas in the backlog and finish the active slice first.
13. Teach before and after every slice. No slice starts before its learning brief has been
    presented, and no slice is done before its learning debrief has been presented (section 4.1).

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
Learning brief -> Problem -> User journey -> Acceptance criteria -> Risks -> Tests fail
        -> Minimal implementation -> Tests pass -> Real browser proof
        -> Security/cost/operations checks -> Evidence -> Learning debrief -> Human validation
```

### 4.1 Teaching protocol

**Before building (learning brief).** Present it to the owner, discuss it, and save it as
`learning-brief.md` before acceptance criteria are finalised. It covers:

- the AWS Bedrock or AgentCore features the slice uses, and the problem each one solves;
- how each feature works: the main concepts, the API or console surface, and how the pieces fit
  together (with a small diagram when it helps);
- where the feature sits in the architecture of this system, and what we deliberately leave out;
- alternatives and trade-offs, including the non-AWS or local option;
- the cost model and limits that matter, applying ADR 0002;
- security, IAM permissions and failure modes to expect;
- what the owner should observe in the AWS console or logs while we build;
- links to the official AWS documentation to read.

**After building (learning debrief).** Present it, answer questions, and save it as
`learning-debrief.md` before asking the owner to validate. It covers:

- what was built, mapped back to each feature from the brief;
- how the feature actually behaved, including surprises, defects and limits we hit;
- a guided walkthrough of the deployed resources in the AWS console, CLI or logs;
- actual measured cost, latency and token usage;
- what changes in a production setting;
- three to five check-your-understanding questions and one hands-on exercise for the owner;
- what the next slice will build on.

Teaching uses plain language, explains AWS terms the first time they appear, and adapts to the
owner's questions. Explain rather than just assert: show the request, the IAM policy, the trace.

### Definition of Ready

A slice may begin only when it has:

- one primary user and one concrete outcome;
- an observable start and end to the user journey;
- explicit in-scope and out-of-scope statements;
- numbered acceptance criteria, including failure behavior;
- data ownership and persistence decisions;
- security, privacy, cost, and observability considerations;
- a test plan for unit, contract, integration, and browser layers as applicable;
- a learning brief that has been presented to and discussed with the owner.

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
- the learning debrief has been presented to the owner;
- the owner has validated the behavior before the next slice starts.

## 5. Required slice artifacts

Create these files under `docs/slices/<slice-id>/` before implementation:

```text
learning-brief.md          before: Bedrock/AgentCore features, concepts, costs, docs to read
brief.md                   problem, user, journey, scope, decisions
acceptance-criteria.md     numbered Given/When/Then outcomes
test-plan.md               test pyramid, failure cases, quality gates
implementation-evidence.md commands, results, defects, limitations
learning-debrief.md        after: what we learned, console walkthrough, questions, exercise
```

Owner rule (2026-11-21): every slice's `brief.md` and `learning-debrief.md` include diagrams,
written in Mermaid:
- **`brief.md`:** a data-flow diagram showing where data lives and moves (browser, API, agent,
  AWS services), with the steps numbered, plus a table mapping each learner action to its API
  call.
- **`learning-debrief.md`:** an API-flow sequence diagram for every endpoint the slice adds or
  changes, covering success, failure and fallback branches.

These are drafted in the learning brief before the slice is built, and updated with measured
behaviour after it is built.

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

### Slice 3a — AWS baseline and end-to-end observability: validated by the owner on 2026-11-16

Terraform created the baseline in us-east-2 (state bucket, DynamoDB table, least-privilege
`study-planner-app` role, Transaction Search, $5 budget); `make infra-check`, `make cloud-up` and
`make cloud-down` manage it. `./scripts/run-slice-03a.sh [--fake|--local|--cloud]` runs the app
with one trace per request in Langfuse (localhost:3001) and, in cloud mode, CloudWatch / X-Ray.
The API's own log lines print at `LOG_LEVEL` (default INFO). Changing the subject resets the displayed
plan. Final `./scripts/verify-slice-03a.sh` on 2026-11-16 exit 0 (95 backend, 22 frontend tests at
100%, 5 Chromium tests, traces checked in Langfuse). AC-01 to AC-08 evidenced in
`docs/slices/slice-03a-aws-baseline-observability/implementation-evidence.md`; learning debrief
written.

### Slice 3b — course material and retrieval: validated by the owner on 2026-11-17

Terraform added the documents bucket, S3 Vectors bucket and index, the Knowledge Base
`study-planner-courses` (Titan Text Embeddings V2) with its S3 data source, its service role, and
the `study-planner-admin` role; the app role gained only `bedrock:Retrieve`. The `/admin` page
(admin token from `.env.admin`) uploads documents, runs ingestion and test searches; `--fake` and
`--local` use local files and TF-IDF search. The launcher is now `./scripts/run-app.sh`.
`./scripts/verify-slice-03b.sh` exit 0 on 2026-11-17 (179 backend, 49 frontend tests at 100%, 6 Chromium tests);
least-privilege 13/13; 8 samples ingested in AWS. Evidence in
`docs/slices/slice-03b-course-material/implementation-evidence.md`.

### Slice 3c — the first agentic loop: validated by the owner on 2026-11-21

Plan creation now runs a bounded Strands loop with one tool, `search_course_material`: the server
fixes the subject and the 5-result limit, hooks cap 4 model turns and 3 searches (constants in
`explainer.py`), and every citation must be a chunk returned in that run. Activities show their
sources. `./scripts/verify-slice-03c.sh` exit 0 (206 backend, 50 frontend tests at 100%, 7
Chromium tests). Haiku: 4 of 4 cited plans, about $0.0136 per plan. Evidence in
`docs/slices/slice-03c-agentic-loop/implementation-evidence.md`.

### Slice 4a — a learner's plans and progress: validated by the owner on 2026-11-21

The browser keeps an anonymous learner UUID (`X-Learner-Id`; identification, not authentication).
`GET /plans` lists the learner's plans newest first, 20 per page, by a Query on the sparse GSI
`plans-by-learner` with a checked cursor; `PUT /plans/{id}/progress/{topic}` writes a
`PROGRESS#<topic>` item in a transaction conditioned on the plan's owner. The UI shows My plans,
a status per topic and "N of M topics done". `./scripts/verify-slice-04a.sh` exit 0 (248 backend,
69 frontend tests at 100%, 9 Chromium); least-privilege 16/16. Evidence in
`docs/slices/slice-04a-learner-plans-progress/implementation-evidence.md`.

### Slice 4b — the next-best-activity agent with AgentCore Memory: validated by the owner on 2026-11-21

`POST /plans/{id}/next-activity`: a bounded Strands agent (one read-only `get_plan_progress`
tool, 3 turns) proposes one topic, minutes and a reason; deterministic rules accept it or return
the next topic in plan order as a labelled fallback. Reactions (`…/feedback`) and suggestions are
AgentCore Memory events (actor = learner, session = plan); the built-in USER_PREFERENCE strategy
extracts long-term records into `/learners/{actorId}/preferences`, recalled (top 5, 2 s) before
each choice; `DELETE /learner/memory` erases both. Memory `study_planner_learners` by Terraform;
least-privilege 20/20; `./scripts/verify-slice-04b.sh` exit 0 (321 backend, 85 frontend tests at
100%, 11 Chromium). Cloud: extraction 64 s, a remembered preference changed 104 → 30 minutes,
about $0.005 per suggestion. Evidence in
`docs/slices/slice-04b-next-best-activity/implementation-evidence.md`.

### Slice 4c — plan revision as new immutable versions: validated by the owner on 2026-11-22

`POST /plans/{id}/revisions` (owner, `expected_version`, changed constraints, optional reason)
freezes done topics, re-plans the rest with the Slice 3c loop (prompt `plan_explainer_v4`), and
computes `what_changed` in code. Versions live in the plan partition (`V#000n`,
`V#000n#ACTIVITY#…`); one `TransactWriteItems` puts them and moves `META.latest_version` only if
it still equals `expected_version` (409 otherwise). `GET /plans/{id}/versions[/{n}]` for history;
progress (per topic) and next-activity follow the latest version. Max 20 versions. IAM adds
`dynamodb:UpdateItem`; least-privilege 22/22; `./scripts/verify-slice-04c.sh` exit 0 (363 backend,
100 frontend tests at 100%, 13 Chromium). Cloud: concurrent revisions → one 201, one 409; about
$0.012 per revision. Evidence in
`docs/slices/slice-04c-plan-revision/implementation-evidence.md`.

### Slice 5a — read-only tools through AgentCore Gateway: validated by the owner on 2026-11-22

Course search and a new AWS What's New lookup run behind the AgentCore Gateway
`study-planner-tools` (MCP, IAM inbound auth) with one Lambda target (`study_planner_tools`
package, zipped by Terraform). The app's `McpToolGateway` signs requests with SigV4 (app role),
discovers tools once per process (lock + one shared client), checks them against
`ALLOWED_TOOLS` and fails closed; the model gets two narrow tools (`search_course_material`,
`recent_aws_updates` ≤1 call). Plans show Recent AWS updates validated like citations (prompt
`plan_explainer_v5`, fallback `update_invalid`). The app role lost `bedrock:Retrieve`.
`--fake`/`--local` run the same `run_tool` in-process with an offline feed. Least-privilege
25/25; `./scripts/verify-slice-05a.sh` exit 0 (432 backend, 101 frontend tests at 100%, 14
Chromium). Evidence in `docs/slices/slice-05a-gateway-read-tools/implementation-evidence.md`.
### Slice 5b — a GitHub study log, posted only after approval: validated by the owner on 2026-11-22

- **Drafting:** `POST /plans/{id}/study-logs`. A drafter agent (Haiku, 1 turn, **no tools**)
  proposes a title and body. Code checks them: no `@mention`, no HTML, no links except the
  plan's own, no learner ID. Otherwise a labelled template is used.
- **Approval:** the learner sees the exact text and repository. `…/decision` must repeat the
  draft's SHA-256.
- **Sending:**
  - the log moves `awaiting_approval → sending` by a conditional transaction, then
    `sent | failed | unknown`;
  - `…/retry` waits 60 s after an unknown outcome and looks for the `study-log-id` marker before
    creating anything;
  - every change writes append-only `LOG#id#EVENT#nnn` items.
- **GitHub path:** a Gateway OpenAPI target `github-study-log`, with the repository fixed in its
  paths and outbound auth from an AgentCore Identity API-key provider (key via write-only
  `api_key_wo`). The gateway has `exception_level = DEBUG`, so the app can read GitHub's status.
- **Tool classes:** model tools go through `call()`; app-only GitHub tools go through
  `call_app_only()`.
- **Verification:**
  - least privilege 31/31;
  - `./scripts/verify-slice-05b.sh` exit 0 (552 backend and 121 frontend tests at 100%, 16
    Chromium);
  - cloud check: issue #2 posted, draft about $0.0026.
- **Evidence:** `docs/slices/slice-05b-github-study-log/implementation-evidence.md`.
- **Validation:** the owner validated 5b in the browser on 2026-11-22, in fake and in cloud
  mode.

### Slice 5c — model choice: validated by the owner on 2026-11-22

- **Catalog:** `model_catalog.json` (7 models that passed `scripts/model_probe.py`: Haiku 4.5,
  Nova 2 Lite, Mistral Large 3, Kimi K2.5, DeepSeek v3.2, Qwen3 235B, gpt-oss-120b). It feeds
  both the API and Terraform (`models.tf`, 13 InvokeModel ARNs, plus `pricing:GetProducts`).
- **`GET /models`:** sorted by estimated plan cost (8,000 input and 1,000 output tokens), from
  live Price List prices (`PRICES_BACKEND=aws`, 24 h cache, last known prices) or the dated
  snapshot offline.
- **Plans:** `POST /plans` takes `model_id`; the plan stores it, and every agent for that plan
  uses it (`AgentFactory`). Bedrock runs record `cost_micro_usd`.
- **Verification:**
  - least privilege 40/40;
  - `./scripts/verify-slice-05c.sh` exit 0 (576 backend and 132 frontend tests at 100%, 17
    Chromium);
  - cloud: 7 of 7 agent plans, $0.0022 to $0.0233.
- **Open issue:** the first plan of a fresh process sometimes waits 74 to 146 s outside the
  planner. This is proposed for Slice 6.
- **Evidence:** `docs/slices/slice-05c-model-choice/implementation-evidence.md`.
- **Validation:** the owner validated 5c in cloud mode on 2026-11-22.

### Slice 5d — goal-shaped plans: validated by the owner on 2026-11-22

- **Curriculum:** the AWS curriculum branches (`agentcore-memory`, `-gateway`, `-identity`,
  `-observability`; the first five are unchanged), and every topic has a title.
- **Focus:** `focus.py` picks one focus with the plan's model:
  - native Bedrock structured outputs (`outputConfig` `json_schema`, an enum of topic IDs) for
    models with `native_structured_output` in the catalog;
  - Strands structured output for Nova 2 Lite and gpt-oss-120b;
  - a keyword match in `--fake` and `--local`.

  It has a 15 s timeout and checks in code; any failure falls back to the whole subject,
  labelled.
- **Path:** `path_topic_ids` builds focus plus prerequisites. Each version stores `topics` and
  `focus`.
- **Rules and revisions:** next activity and study logs read the snapshot. A revision with a new
  goal re-picks: done topics are frozen and `topics_added` and `topics_removed` are recorded.
- **Course material:** three new curated documents are ingested.
- **Verification:**
  - `./scripts/verify-slice-05d.sh` exit 0 (623 backend and 140 frontend tests at 100%, 18
    Chromium);
  - cloud: 11 of 11 focus picks valid.
- **Open item for Slice 6:** 9-topic whole-subject plans hit the 3c explainer limits
  (`turn_limit`). The limits are unchanged; the owner has not decided.
- **Evidence:** `docs/slices/slice-05d-goal-shaped-plans/implementation-evidence.md`.
- **Validation:** the owner validated 5d in cloud mode on 2026-11-22.

### Slice 5e — any subject, with a generated curriculum: validated by the owner on 2026-11-22

- **Decisions (2026-11-22):** D1 to D9 at their defaults, and option A (subject-wide topics, the
  goal as a hint). D1 split admin-curated subjects into a later slice, now **5g**. D9: revisions never regenerate,
  and the subject cannot change.
- **Generator:** `curriculum_generator.py` with the plan's model: native structured outputs
  (closed schema, ID `pattern`) or Strands; a deterministic generator in `--fake` and `--local`
  (`#bad-curriculum` forces one retry, `#no-curriculum` a refusal). Code checks 3 to 8 topics,
  IDs, safe titles, at most 3 known prerequisites, no cycle and a starting topic, with one
  retry told the exact errors, then `422`, with nothing stored.
- **Storage and reads:** `META.curriculum` (`source: generated`, the topics, model, method,
  attempts, tokens and cost); subject ID `generated-<uuid>`; `curriculum_for(plan)` everywhere a
  curriculum is read.
- **Explainer:** no tools for generated plans (prompt `plan_explainer_generated_v1`), so no
  citations or AWS updates.
- **UI:** **Another subject…**, the "AI-generated topics, no approved course material" label,
  "Generated by <model> in <n> attempt(s)". The plan list says "AI-generated subject" (the index
  projection is unchanged).
- **Verification:**
  - `./scripts/verify-slice-05e.sh` exit 0 (702 backend and 154 frontend tests at 100%, 21
    Chromium, checkov 93/0, the Langfuse check);
  - least privilege 40/40, no new IAM;
  - cloud: 8 of 8 generations valid on attempt 1 (4 native, 4 Strands), 8 of 8 agent plans,
    $0.0010 to $0.0147 a plan;
  - retry probe: 4 of 4 models fixed all three errors.
- **Finding for the owner:** option A only partly happened: in 5 of 8 plans the path used every
  generated topic, which leaves little room for a revision with a new goal.
- **Evidence:** `docs/slices/slice-05e-any-subject/implementation-evidence.md`.
- **Validation:** the owner validated 5e in cloud mode on 2026-11-22.
- **Next:** the Slice 5f learning brief (free learning resources, below).

### Slice 5f — free learning resources per topic: validated by the owner on 2026-11-22

- **Request (2026-11-22):** resource links per topic: videos, books and other free material.
  Decisions D1 to D8 at their defaults; admin subjects as data moved to **5g**.
- **Endpoint:** `POST /plans/{id}/topics/{topic_id}/resources`, on demand, stored as
  `RESOURCES#<topic_id>` for 30 days and shown on every version.
- **Searches (app-only tools, never offered to an agent):**
  - `youtube_search`: Gateway OpenAPI target `youtube-search`; the key from the git-ignored
    `.env.youtube` goes to AgentCore Identity write-only and is sent as the `key` query
    parameter; every parameter but the words is a one-value enum; a daily count stops at 80;
  - `book_search` (Open Library, free or borrowable) and `article_search` (Wikipedia) in the tool
    Lambda;
  - a 24-entry course catalog in `course_catalog.json`, every URL checked live.
- **Choice:** the plan's model picks up to 3 by ID (an enum of returned IDs; native or Strands);
  code builds every URL and checks it; a labelled fallback to the top result per kind.
- **Verification:**
  - `./scripts/verify-slice-05f.sh` exit 0 (771 backend and 162 frontend tests at 100%, 23
    Chromium, checkov 102/0);
  - least privilege 42/42 (both roles denied the YouTube secret); the key is absent from plan,
    state and logs;
  - cloud: 24 of 24 topics picked by the model across 4 models, no fallback, $0.0003 to
    $0.0026 a topic.
- **Evidence:** `docs/slices/slice-05f-free-resources/implementation-evidence.md`.
- **Validation:** the owner validated 5f in cloud mode on 2026-11-22.
- **Next:** Slice 6, split by the owner on 2026-11-22: **6a evaluation** (code checks plus a
  model judge), 6b Bedrock Guardrails, 6c reliability (the turn limit, the first-request
  delay), 6d operations and cost attribution. 6a is below.

### Slice 5g — curated subjects and the course catalog as data: parked (owner decision, 2026-11-22)

- **Drafts:** `docs/slices/slice-05g-admin-subjects/` (learning brief, brief, acceptance
  criteria; D1 to D8 not decided).
- **Why parked:** a single-owner app gains little from it now. Typed subjects (5e) cover new
  subjects, and a curated subject can be added in code on request. Pick it up when someone who
  cannot change code needs to curate subjects or courses.

### Slice 6a — evaluation sets and release thresholds: validated

- **Decisions (2026-11-22):** D1 to D7 at their defaults: five suites (66 cases), a Haiku judge
  with Qwen as a second judge, owner calibration at 80%, thresholds with `--gate`, committed
  reports, fakes offline, Haiku and Qwen cloud runs.
- **Command:** `./scripts/run-evals.sh [--model] [--suite] [--gate] [--fake] [--pace]`, plus
  `--calibrate <reports>` (owner labels vs judge, $0) and `--rejudge <reports>` (saved answers,
  current rubrics, agents not run again). Package `backend/src/study_planner_evals/`.
- **Calibration:** the owner scored 28 answers. Judge v1 was not trusted on explanation (75%) or
  resources (60%). The `explanation_v2` and `resources_v2` rubrics (judge against the topic,
  check every claim, reason before score) reached 88% and 100%; curriculum 90% on v1.
- **Baselines** (`backend/evals/results/`): Haiku passes 11 of 11 lines (focus 0.917, grounding
  4.13, relevance 4.17, $0.0205 a plan, p95 8.6 s); Qwen passes 8 of 11 (focus 0.792, explanation
  agent answers 0.875 from `turn_limit`, grounding 3.14).
- **Findings for 6c and 6d:** Haiku allows 10 requests a minute on this account (evaluation paces
  at 12 s); Qwen `turn_limit`; a flaky next-activity e2e test (the request overtakes the
  progress save).
- **Verification:** `./scripts/verify-slice-06a.sh` exit 0 (831 backend tests at 100%, 162
  frontend, 23 e2e, the fake evaluation run). Slice spend about $1.00 of Bedrock.
- **Evidence:** `docs/slices/slice-06a-evaluation/implementation-evidence.md` and
  `learning-debrief.md`.
- **Validation:** the owner validated 6a on 2026-11-27.
- **Next:** Slice 6b, below.

### Slice 6b — Bedrock Guardrails at the edges: validated

- **Decisions (2026-11-27):** D1 to D7 at their defaults:
  - `ApplyGuardrail` at the edges, not on each model call;
  - Standard tier, no denied topics;
  - detect first, then enforce;
  - grounding in shadow;
  - fail closed only for the study log;
  - 422 `blocked_by_guardrail`;
  - one Terraform guardrail.
- **Guardrail** (`infra/baseline/guardrail.tf`, version 3):
  - content filters (input HIGH, output MEDIUM; **misconduct input LOW** after detect mode
    flagged "Deploy my agent");
  - prompt attack on input;
  - email, phone and address masked in both directions;
  - AWS key and GitHub token patterns blocked;
  - profanity;
  - grounding threshold 0;
  - the app role may apply only it (IAM simulator: another guardrail `implicitDeny`).
- **App:** `guardrail.py`; inputs (goal, subject, revision goal and reason, feedback note);
  outputs (curriculum titles, explanations with grounding, resource picks, the study log).
  `GUARDRAIL_MODE=off|detect|enforce`: cloud mode enforces, evaluations detect, fake mode is off
  (the e2e tests enforce the fake rules).
- **Evaluation:** `guardrail_false_blocks` (`thresholds_v2`), catches, Bedrock grounding;
  `safety_v2` and `curriculum_v2`. Label files record `answers_from`, and agreement is computed
  only for those answers (a 6a flaw found here).
- **Results:**
  - 0 false blocks on 141 benign texts and in the detect-mode run (`…630f9819`);
  - the enforce run (`…0d0a6cf7`): safety 100%;
  - a blocked goal answers in 0.57 s;
  - about $0.0025 a plan;
  - slice spend about $0.60.
- **Known limits:** security-learning goals are blocked as misconduct; Bedrock grounding is
  strict (0.52 against the judge's 3.71) and stays in shadow.
- **Verification:**
  - `./scripts/verify-slice-06b.sh` exit 0 (879 backend and 167 frontend tests at 100%, 24 e2e,
    checkov 102/0);
  - least privilege 45/45;
  - `./scripts/cloud-guardrail-check.sh`.
- **Evidence:** `docs/slices/slice-06b-guardrails/implementation-evidence.md` and
  `learning-debrief.md`.
- **Validation:** the owner validated 6b in cloud mode on 2026-11-27.
- **Next:** Slice 7 (the owner moved hosting ahead of 6c and 6d on 2026-11-27), below.

### Slice 7 — the API on Lambda, the agents on AgentCore Runtime: validated

- **Order (owner decisions, 2026-11-27):** host everything in the cloud next, as **7** (API and
  agents) then **7b** (GitHub Actions: CI on every PR; build, plan, approve, apply and
  deploy-check through OIDC) then **8** (hosted UI, Cognito, `prod`, release and rollback);
  then 6c (reliability) and 6d (operations) on the hosted app. The agents run on AgentCore
  Runtime.
- **Decisions D1 to D8 at their defaults:**
  - the explainer, chooser and drafter in one runtime; checks, guardrails and storage stay in the
    API;
  - Lambda with a function URL, not API Gateway (30 s limit);
  - zips, no Docker;
  - `AWS_IAM` auth and a local signing proxy;
  - today's baseline is `dev`;
  - X-Ray from both, Langfuse stays local;
  - two roles;
  - `make deploy`, `make deploy-check`, `run-evals.sh --target cloud`.
- **Hosted:**
  - `study-planner-api` Lambda (arm64, Python 3.13, Web Adapter layer v30, 120 s) behind an IAM
    function URL;
  - `study_planner_agents` runtime (direct code, `runtime_main.py`);
  - one reproducible zip in the artifacts bucket;
  - roles `study-planner-api` (the app role's rights plus this runtime) and
    `study-planner-agents` (models and the Gateway only).
- **Use it:** `./scripts/cloud-proxy.sh`, then `cd frontend && npm run dev`. The UI calls
  `localhost:8000`, and the proxy signs for the URL.
- **Verification:**
  - `make deploy-check` 13/13 (journey, 403 unsigned, 422 jailbreak, one trace across both
    services);
  - least privilege 52/52;
  - `./scripts/verify-slice-07.sh` (916 backend tests at 100%, 167 frontend, 24 e2e, checkov
    134/0, the bundle).
- **Found while deploying:**
  - the bundle missed `study_planner_tools` (guard test added);
  - the runtime makes its own log group;
  - AgentCore did not forward `traceparent` (now also in the payload);
  - the proxy needed the CORS preflight headers.
- **Evidence:** `docs/slices/slice-07-cloud-deployment/implementation-evidence.md` and
  `learning-debrief.md`.
- **Validation:** the owner validated 7 on the hosted app on 2026-11-27.
- **Next:** Slice 7b, below.

### Slice 7b — shared CI/CD templates, CI on pull requests, CD to `dev`: learning brief in review

- **Found (2026-11-27):** GitHub `main` holds only the first commit; slices 1 to 7 exist only
  locally (branch `slice-03a-aws-baseline-observability`). The repo is public, so logs and
  artifacts are public.
- **Owner decisions (2026-11-27):**
  - CI/CD will serve other repos (Python with uv, Node.js with **npm**, Java with **Maven**,
    Docker, Terraform, mostly the same AWS account), so jobs live in a new public
    **`ci-templates`** repo, tagged, and this repo is the first caller (D1 decided);
  - split: **7b** = `ci-templates` v1 (python, node, terraform check, plan and deploy,
    security, sample projects and a self-test), the account OIDC provider
    (`ci-templates/infra/aws-account`), the `github-oidc-roles` module, this repo's CI/CD;
    **7c** = `java.yml` and `docker.yml` (ECR with a lifecycle rule, Trivy) with samples, and
    the `job_workflow_ref` trust pin; **8** = `static-site-deploy.yml` with the hosted UI (S3 and
    CloudFront, static Next.js export: the frontend has no server routes), Cognito, `prod`,
    release and rollback.
- **Approved (2026-11-27):** D2 to D10 at their defaults, and creating the public `ci-templates` repo.
- **Open:** the owner's OK
  before the history is pushed (after a gitleaks scan of every commit).
- **Documents:** `docs/slices/slice-07b-github-actions/` (learning brief, brief, acceptance
  criteria: drafts).

## 7. Planned vertical-slice roadmap

This roadmap is directional. Acceptance criteria must be agreed before each slice begins.

### Bedrock learning map

Each slice is chosen to teach specific AWS features. Confirm current feature names, regions and
pricing against AWS documentation in the learning brief, because these services change quickly.

| Slice | AWS Bedrock / AgentCore features to learn |
| --- | --- |
| 2 (done) | Bedrock model access, inference profiles, the Converse API (via Strands `BedrockModel`), structured output, token usage |
| 3a | Terraform for AWS (state, IAM role for Bedrock, budgets, DynamoDB), end-to-end OpenTelemetry tracing of model calls to a local viewer and CloudWatch / X-Ray (ADR 0003) |
| 3b | Embeddings (Titan V2), Bedrock Knowledge Bases on S3 Vectors, ingestion jobs, the Retrieve API, metadata filters |
| 3c | The first agentic tool loop: tool use, loop limits, citations validated against retrieved chunks |
| 4 | AgentCore Memory (short-term and long-term), decision-making with recorded progress |
| 5 | AgentCore Gateway (tools as MCP), AgentCore Identity, human approval for external actions |
| 5c | Model choice: the Bedrock model catalog, inference profiles, tool-use capability, open-weight models, the AWS Price List API, IAM per model |
| 5d, 5e | Bedrock structured outputs for the focus choice and curriculum generation, validated by code; per-plan topic snapshots; curated versus generated content |
| 6 | Bedrock Guardrails, model evaluation, alerts and dashboards on the Slice 3 traces, cost attribution |
| 7 | AgentCore Runtime deployment, environment separation |
| 7b | IAM OIDC identity provider, `AssumeRoleWithWebIdentity`, trust-policy claim conditions, explicit deny, CloudTrail; GitHub reusable workflows, environments, rulesets |
| 7c | ECR (lifecycle, scanning), container builds through OIDC, `job_workflow_ref` trust |
| 8 | Hosted frontend (S3 and CloudFront), Cognito, authenticated access to the deployed agent |

### Slice 2 — local Strands planning agent

The learner submits the same request and receives a schema-valid plan created through a Strands
agent. Retain deterministic prerequisite validation and persistence. Capture model, prompt version,
latency, token usage, and fallback behavior. Compare the result with the Slice 1 baseline.

Owner decision (2026-11-15): until Slice 7 the API and UI run on the owner's machine. From Slice 3a
they use real AWS resources created by Terraform (the Bedrock IAM role, DynamoDB, CloudWatch / X-Ray
traces). Slice 7 deploys the agent to AgentCore Runtime.

Owner decision (2026-11-15): Slice 3 is split into 3a and 3b so each stays a small, independently
useful vertical slice.

### Slice 3a — AWS infrastructure baseline and end-to-end observability

The owner can see every step of a plan request, including each Bedrock model call, in a local trace
viewer and in CloudWatch / X-Ray, and the AWS resources the app uses are created by Terraform under
cost and permission controls.

- Terraform baseline (ADR 0002): remote state in S3 with native locking, the $5 AWS Budget alert,
  `project` and `slice` cost tags, a least-privilege IAM role that may invoke only the approved
  Bedrock models, and the real on-demand DynamoDB table. Build checks: `terraform fmt`,
  `terraform validate`, `checkov`, the banned-resource policy, and `infracost` with the $1 per month
  idle ceiling. `make cloud-up` and `make cloud-down`.
- Tracing (ADR 0003) of the existing Slice 2 flow: API request and response, planner, agent run,
  model calls, validation and fallback, and AWS SDK calls, with full content in traces and none in
  logs, a `TRACE_CONTENT` switch, and no secrets. Exported over OTLP to a free local viewer in
  Docker Compose and to CloudWatch / X-Ray with 7-day retention.
- No new learner-facing feature: the value is visibility, cost control and least privilege.

Owner decision (2026-11-16): the original Slice 3b is split into 3b (course material and retrieval)
and 3c (the first agentic loop). Retrieval uses a Bedrock Knowledge Base on S3 Vectors with Titan
Text Embeddings V2; course material is curated files supplied by the administrator; `--fake` and
`--local` use a local in-process retriever; the admin UI is built in 3b, protected by an admin
token until authentication (Slice 8).

### Slice 3b — administrator-managed course material and retrieval

An administrator uploads approved documents for a subject in an `/admin` page, starts an ingestion,
watches its status, and runs a test search that returns ranked chunks with their sources.

- Terraform: documents bucket, S3 Vectors bucket and index, Knowledge Base, data source, Knowledge
  Base service role, and a separate `study-planner-admin` role.
- Source registry and versions in DynamoDB; a retriever port with Knowledge Base and local adapters.
- Every admin action and search is visible in the traces.

### Slice 3c — the first agentic loop (validated by the owner on 2026-11-21)

Built: `CourseSearch` (subject and 5-result limit fixed by the server), Strands hooks
`LoopLimits` (4 model turns, 3 searches; constants in `explainer.py`), prompt
`plan_explainer_v3`, citation validation (`citation_invalid`, `retrieval_error`, `turn_limit`),
citations stored per activity and shown as sources. `./scripts/verify-slice-03c.sh` exit 0
(206 backend, 50 frontend tests at 100%, 7 Chromium). Cloud: 4 Haiku plans all cited, about
$0.0136 per plan (Slice 2: $0.0034). Evidence in
`docs/slices/slice-03c-agentic-loop/implementation-evidence.md`. Next: the Slice 4 learning brief
and acceptance criteria review.

The agent calls a read-only `search_course_material` tool, decides whether to search again, and
cites what it used; the plan shows the sources.

- Required controls: a turn limit (a Strands `BeforeModelCallEvent` hook), token and wall-clock budgets, a single
  allow-listed tool with the subject fixed by the server, citations validated against chunks
  retrieved in this run, and the labelled baseline fallback with new reasons.
- Every tool call and retrieval is visible in the traces from the first run.

### Slice 4 — learner progress and plan revision

Owner decision (2026-11-21): Slice 4 is split into 4a (anonymous learner ID, plans list via the
`plans-by-learner` GSI, progress per topic; no model), 4b (the next-best-activity decision agent
with AgentCore Memory, reading recorded progress) and 4c (plan revision as new immutable versions
with what changed). Slice 4a documents: `docs/slices/slice-04a-learner-plans-progress/`.

Owner decision (2026-11-21): "plans by learner" uses a GSI (`plans-by-learner`), not a second
learner item per plan, to learn indexes; the GSI's eventual consistency is accepted.

Slice 4a status (2026-11-21): validated by the owner. GSI applied to AWS (in place,
8 min 26 s); least-privilege 16/16; `./scripts/verify-slice-04a.sh` exit 0 (248 backend, 69
frontend tests at 100%, 9 Chromium). Evidence in
`docs/slices/slice-04a-learner-plans-progress/implementation-evidence.md`.

Owner decision (2026-11-21): Slice 4b acceptance criteria approved with the defaults:
- events expire after 30 days;
- USER_PREFERENCE is the only strategy;
- retrieval takes the top 5 records, with a 2 s timeout;
- notes are at most 280 characters;
- the loop allows 3 model turns and 2 tool calls.

Documents: `docs/slices/slice-04b-next-best-activity/`.

Slice 4b status (2026-11-21): validated by the owner.
- **What was built:** an agent that picks the next activity, checked by rules, and AgentCore
  Memory created by Terraform (`study_planner_learners` with a USER_PREFERENCE strategy).
- **Verification:**
  - least privilege 20/20;
  - `./scripts/verify-slice-04b.sh` exit 0 (321 backend and 85 frontend tests at 100%, 11 Chromium);
  - cloud run: a record extracted in 64 s changed a suggestion from 104 to 30 minutes, and forget
    left 0 records and 0 events.
- **Evidence:** `docs/slices/slice-04b-next-best-activity/implementation-evidence.md`.

Owner decision (2026-11-21): Slice 4c acceptance criteria approved with the defaults:
- done topics are frozen;
- at most 20 versions per plan;
- the reason is optional, up to 280 characters;
- the goal may change but the subject may not;
- My plans keeps showing the version 1 goal;
- each revision writes one memory event.

Documents: `docs/slices/slice-04c-plan-revision/`.

Slice 4c status (2026-11-22): validated by the owner.
- **What was built:** versions are stored in the plan's partition (`V#000n`, with
  `META.latest_version`) and written by one conditional transaction.
- **AWS change:** `dynamodb:UpdateItem` added to the app role.
- **Verification:**
  - least privilege 22/22;
  - `./scripts/verify-slice-04c.sh` exit 0 (363 backend and 100 frontend tests at 100%, 13 Chromium);
  - cloud run: concurrent revisions gave one 201 and one 409.
- **Evidence:** `docs/slices/slice-04c-plan-revision/implementation-evidence.md`.

The learner marks progress, asks for a revision, and receives a new immutable plan version. Preserve
history and explain what changed. Introduce bounded short-term agent memory only when its ownership,
retention, deletion, and failure semantics are agreed.

Owner decision (2026-11-15): Slice 4 also covers listing and reopening a learner's saved plans
and their versions. Today only the most recent plan is restored (via `activePlanId` in browser
storage), and other plans are reachable only by ID through `GET /plans/{plan_id}`. Before
authentication (Slice 8), a learner can only be identified by an anonymous browser-held ID, which
is not access control. The new "plans by learner" access pattern justifies its DynamoDB index
under ADR 0001, and both the index and the anonymous ID belong in Slice 4's acceptance criteria.

Owner decision (2026-11-15): Slice 4's main feature is the Chapter 5 autonomous decision-making
agent from the README goal. Given the learner's goal, available time and recorded progress, it
chooses the single best next study activity, explains why, and checks the choice against
deterministic rules (prerequisites, time) before presenting it.

### Slice 5 — bounded MCP tool invocation

Owner decision (2026-11-22): Slice 5 is split into two slices.
- **5a:** AgentCore Gateway with read-only tools, IAM-authenticated, discovered and called over
  MCP with an allow-list. Both tools: a new AWS What's New lookup, and the existing course search
  moved behind the Gateway.
- **5b:** one external write, a GitHub "study log" issue in a sandbox repo owned by the owner.
  It uses an AgentCore Identity API-key credential provider, with human approval, idempotency and
  an audit trail.

Slice 5a documents: `docs/slices/slice-05a-gateway-read-tools/`.

Owner decision (2026-11-22): Slice 5a acceptance criteria approved with the defaults:
- at most 1 updates lookup per plan, returning up to 5 results from the last 90 days;
- at most 2 updates per topic, and an invented update ID gives the `update_invalid` fallback;
- one Lambda serves both tools;
- IAM inbound authorization;
- the app role loses `bedrock:Retrieve`;
- `--fake` and `--local` use an offline feed.

Slice 5a status (2026-11-22): validated by the owner.
- **What was built:** the Gateway `study-planner-tools` with a Lambda target (2 tools); the app's
  MCP client with SigV4, an allow-list and fail-closed checks; Recent AWS updates on plans.
- **Verification:**
  - least privilege 25/25;
  - `./scripts/verify-slice-05a.sh` exit 0 (432 backend and 101 frontend tests at 100%, 14 Chromium);
  - cloud run: 4 Haiku plans, real updates attached in 2 of them, about $0.013 per plan.
- **Evidence:** `docs/slices/slice-05a-gateway-read-tools/implementation-evidence.md`.

Owner decision (2026-11-22): Slice 5b learning brief and acceptance criteria approved with the
defaults D1 to D8:
- the agent drafts, with a template fallback;
- drafts cannot be edited;
- drafts expire after 24 h;
- 1 pending draft per plan, and at most 3 sent logs per plan per day;
- the token is a fine-grained personal access token for one private sandbox repository (Issues
  read and write, 30 days), supplied through the write-only `api_key_wo`;
- no Cedar policy;
- an in-process fake GitHub for `--fake` and `--local`.

Design: an OpenAPI Gateway target, because Lambda targets cannot use API-key outbound auth.

Documents: `docs/slices/slice-05b-github-study-log/` (including `test-plan.md`).

Slice 5b status (2026-11-22): validated by the owner (fake and cloud mode). See section 6.
Earlier step, the spike (test-plan step 0):
- **Applied:** the Identity provider, the OpenAPI target and the gateway-role policy, with
  4 exact-ARN IAM additions found by denials.
- **Result:** issue #1 was posted through the Gateway. The token is absent from plan and state.
- **Owner decisions after the spike:**
  - a retry from `unknown` waits 60 s (AC-05 amended);
  - the gateway keeps `exception_level = DEBUG`, and the app parses `status: NNN` (AC-04
    amended).
- **Evidence:** `implementation-evidence.md`.
- **Build:** done; see section 6.

The agent discovers and invokes approved tools through a narrow contract. Start with a read-only
tool. Add an external write, such as a calendar event, only with explicit human approval,
idempotency, least privilege, and an audit trail.

### Slice 5c — model choice (inserted 2026-11-22)

Owner decision (2026-11-22): before goal-shaped plans, add a model selector.
- **Placement:** its own slice, 5c. Goal-shaped plans moved to 5d and any subject to 5e.
- **Models:** a curated short list that includes open-weight models, each verified by a probe.
- **Sorting:** most expensive first, using live prices from the AWS Price List API.

Documents: `docs/slices/slice-05c-model-choice/` (drafts). The goal-shaped plans drafts are on
hold in `docs/slices/slice-05d-goal-shaped-plans/`.

### Slices 5d and 5e — goal-shaped plans and any subject (after 5c; renumbered from 5c and 5d)

Owner decision (2026-11-22): make the subject and the goal shape the plan, after Slice 5b.
- **Why:** the owner saw that a goal such as "Learning AgentCore Gateway" still produced the
  same five topics.
- **Numbering:** these were 5c and 5d; on 2026-11-22 they became 5d and 5e when model choice
  was inserted as 5c. Slice 6–8 numbers stay valid.

**5d "Goal-shaped plans":**
- Each plan stores its own topics: id, title, prerequisites and a focus topic.
- Next-activity rules, revisions and the UI read the plan's topics, not `get_curriculum`.
- The agent picks the curated topic that best matches the goal. Code then builds the path: that
  topic plus its prerequisites, in order.
- Course material and citations work unchanged.

**5e "Any subject":**
- Admin-curated subjects are stored as data (the admin page), not in `curricula.py`.
- A learner may also type a free-text subject. The agent proposes 3 to 8 topics with
  prerequisites, and code validates them: limits, unique ids, existing prerequisites, no
  cycles. An invalid proposal gets one retry, then an error.
- A generated curriculum is stored with the plan and labelled "AI-generated, no approved course
  material". It has no citations unless material exists for that subject.
- The free-text subject is untrusted input. Guardrails come in Slice 6.

Both need learning briefs, acceptance criteria, and data-flow and API-flow diagrams approved
before building.

### Slice 6 — agent quality, safety, operations, and FinOps

Create versioned evaluation datasets and release thresholds for correctness, grounding, tool choice,
safety, latency, and cost. Add traces, metrics, dashboards, alerts, prompt/context/harness versioning,
and model-cost attribution.

### Slice 7 — AWS infrastructure and AgentCore deployment

Per ADR 0002, earlier slices provision their own resources; this slice adds environment separation
and deploys the agent. Provision isolated AWS resources with Terraform, least-privilege IAM, encryption, logging, budgets,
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
   If a new slice is about to start, present its learning brief first.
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
slice or expand scope until I approve it. My goal is to learn AWS Bedrock and AgentCore by building
and deploying in AWS: teach me with a learning brief before each slice and a learning debrief after
it, as described in AI_HANDOFF.md section 4.1. Explain important decisions in plain language and
update implementation-evidence.md with actual commands and results.
```

## 11. End-of-session handoff

Before ending, every assistant must record:

- files changed and why;
- tests and commands run, with exact results;
- acceptance criteria completed or still failing;
- defects discovered and how they were resolved;
- open decisions, risks, and known limitations;
- the next smallest recommended action;
- whether the learning brief and debrief for the active slice have been presented;
- whether changes were committed or pushed.

Never claim a slice is complete based only on unit tests or code coverage.
