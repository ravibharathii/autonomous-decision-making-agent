# Personalized Study Planning Agent

An instructor-led, incremental implementation of the Chapter 5 Autonomous Decision-Making Agent from *30 Agents Every AI Engineer Must Build*, applied to personalized study planning.

For a model-neutral continuation guide usable by Claude, Gemini, Codex, or another AI assistant,
read `AI_HANDOFF.md` before making changes.

## Goal

Build a domain-neutral agent that reviews a learner's chosen subject, goal, available study time, and current progress; selects the most appropriate next study activity; and explains its decision. We will first build the smallest understandable local version using Python and Strands, then evolve it toward an enterprise-ready AWS Bedrock AgentCore deployment.

The decision engine must not contain AWS-, Azure-, or course-specific rules. Subject-specific curricula and resources will be supplied as replaceable configurations, allowing the same agent to teach AWS Bedrock AgentCore, Azure AI Foundry, or another subject without rewriting its core logic.

## First learning scenario

Our first curriculum will cover AWS Bedrock AgentCore. Given its configured topics and a fixed amount of available time, the agent will choose exactly one next study activity. A future Azure AI Foundry curriculum will use the same agent and decision process.

The initial version will:

- accept a subject, learning goal, available time, and completed topics;
- load the selected subject's curriculum;
- choose one next topic from that curriculum;
- explain why that topic is the appropriate next step;
- make no calendar changes and invoke no external tools.

Later versions will add progress tracking, AgentCore Memory, Knowledge Bases, MCP tools through AgentCore Gateway, calendar integration, evaluations, and human approval for external actions.

## Learning path

We will add one capability at a time and validate it before continuing:

1. Define the agent's goal and decision loop.
2. Build and run a minimal local Strands agent.
3. Add bounded tools and structured state.
4. Add automated tests and failure scenarios.
5. Add security, observability, and evaluation.
6. Provision AWS infrastructure with Terraform.
7. Deploy to Bedrock AgentCore and verify it remotely.

## Slice 1: working vertical slice

Slice 1 is implemented and was validated by the owner on 2026-11-15. It deliberately establishes a deterministic baseline before Strands and
Bedrock are introduced, so later agent decisions can be compared with known behavior.

```text
Learner in browser
       |
       v
Next.js study-plan form
       |  GET /subjects, POST /plans, GET /plans/{id}
       v
Python + FastAPI
       |  prerequisite-aware deterministic planner
       v
DynamoDB Local (authoritative storage)
       |
       +---- page refresh retrieves the same plan
```

The working slice includes:

- an accessible Next.js user interface with real subject selection
  (AWS Bedrock AgentCore or Azure AI Foundry, served by `GET /subjects`);
- a typed Python API with input validation and correlation identifiers;
- a domain-neutral, prerequisite-aware planning algorithm;
- atomic and conditional DynamoDB plan persistence;
- recovery of the active plan after a browser refresh;
- unit, API contract, DynamoDB integration, component, and Chromium acceptance tests;
- 100% statement, branch, function, and line coverage for handwritten application code;
- linting, strict type checking, a production frontend build, and a zero-vulnerability npm audit.

No AWS account or cloud resource is used in Slice 1. DynamoDB Local gives us the real data model
and SDK behavior without cost. Terraform, Strands, Bedrock, security hardening, cloud
observability, and AgentCore deployment remain later vertical slices.

## Run the application

Prerequisites: Docker, Python 3.13 with `uv`, Node.js 22, and npm.

Install once:

```bash
cd backend && uv sync --all-groups
cd ../frontend && npm install && npx playwright install chromium
```

Start the UI, API, and DynamoDB Local:

```bash
./scripts/run-slice-01.sh
```

Open `http://localhost:3000`. Stop the UI and API with `Ctrl+C`; DynamoDB Local remains available
so saved plans are retained in the Docker volume.

## Verify the complete slice

```bash
./scripts/verify-slice-01.sh
```

This one command starts DynamoDB Local, creates its table idempotently, runs every backend and
frontend quality gate, creates a production build, and runs the real browser journey.

## Slice 2: Strands planning agent

Validated by the owner on 2026-11-15.

A Strands agent adds a goal-specific explanation and suggested minutes to each planned topic. The
topic order stays deterministic, and output that breaks the schema, the topic order or the time
budget falls back to the labelled Slice 1 plan.

```bash
./scripts/run-slice-02.sh            # fake model: free and deterministic
./scripts/run-slice-02.sh --local    # Ollama (OLLAMA_MODEL, default gemma4:latest)
BEDROCK_MODEL_ID=us.anthropic.claude-opus-5-5 ./scripts/run-slice-02.sh --cloud   # Amazon Bedrock
./scripts/verify-slice-02.sh         # every quality gate, no model cost
```

Opt-in real-model browser test (from `frontend/`), for example with Ollama:
`MODEL_PROVIDER=ollama OLLAMA_MODEL=gemma4:latest PLANNER_TIMEOUT_SECONDS=180 npm run test:e2e:real`.

## Slice 3a: AWS baseline and observability

```bash
make infra-check                 # offline Terraform, checkov and policy gates
make cloud-up                    # bootstrap state, plan, policy check, apply (needs terraform.tfvars)
./scripts/run-app.sh --cloud     # Bedrock via the app role, AWS table, traces to Langfuse + CloudWatch
./scripts/verify-slice-03a.sh    # every offline gate, traces checked in local Langfuse
make cloud-down                  # remove everything except the state bucket
```

Langfuse runs at http://localhost:3001 (login `owner@study-planner.local`, password in the
git-ignored `.env.observability`).

## Slice 3b: course material and retrieval

```bash
./scripts/run-app.sh --cloud            # or --local / no flag: local files and search, $0
./scripts/seed-course-material.sh       # upload the 8 sample documents and start an ingestion
grep ADMIN_TOKEN .env.admin             # token for http://127.0.0.1:3000/admin
./scripts/verify-slice-03b.sh           # every offline gate, including the admin browser journey
./scripts/verify-least-privilege.sh     # opt-in: what the app and admin roles may and may not do
```

The admin page uploads approved documents per subject, starts a Bedrock Knowledge Base ingestion
(Titan Text Embeddings V2 into an S3 Vectors index) and runs a test search.

## Slice 3c: the first agentic loop

```bash
./scripts/run-app.sh --cloud            # Haiku 4.5 + Knowledge Base (about $0.014 per plan)
./scripts/seed-course-material.sh       # the agent can only cite ingested material
./scripts/verify-slice-03c.sh           # every offline gate; the loop runs on a scripted model
```

The planning agent now has one tool, `search_course_material`, decides what and how often to
search (at most 3 searches and 4 model turns), and cites the passages it used. Citations are
checked against what the search returned in that run; the plan shows each activity's sources.

## Slice 4a: a learner's plans and progress

```bash
./scripts/run-app.sh                    # DynamoDB Local gains the plans-by-learner index automatically
./scripts/verify-slice-04a.sh           # every offline gate
./scripts/verify-least-privilege.sh     # AWS: the app may Query the index, never Scan the table
```

My plans lists every plan made in this browser, newest first, from the DynamoDB GSI
`plans-by-learner`. Each topic can be marked not started, in progress or done, and the plan shows
how many are done. The learner is an anonymous ID kept in the browser: it identifies, it does not
authenticate (sign-in is Slice 8).

## Slice 4b: what should I study next?

```bash
./scripts/run-app.sh                    # fake chooser, in-process learner memory, $0
./scripts/run-app.sh --cloud            # Haiku chooser, AgentCore Memory (needs `make cloud-up`)
./scripts/verify-slice-04b.sh           # every offline gate
./scripts/verify-least-privilege.sh     # AWS: the app may write and search its memory, never manage it
```

An open plan has **What should I study next?**. An agent (Strands, one read-only
`get_plan_progress` tool, at most 3 turns) proposes one topic, its minutes and a reason; fixed
rules accept it only if the topic is not done, its prerequisites are done and the minutes fit the
week, otherwise the next topic in plan order is shown, labelled. Reactions (*Good pick*, *Too
hard*, *Not now*, optional note) become AgentCore Memory events; the built-in USER_PREFERENCE
strategy turns them into long-term records per learner that shape later suggestions.
**Forget what you know about me** erases them. Progress itself stays in DynamoDB.

## Slice 4c: revise a plan, keep its history

```bash
./scripts/run-app.sh                    # revisions with the fake explainer and DynamoDB Local
./scripts/verify-slice-04c.sh           # every offline gate
```

**Revise this plan** changes minutes per week, weeks or the goal (with an optional reason) and
creates a new immutable version: finished topics are kept, the rest is re-planned by the agent,
and the version lists **What changed** (computed by code). **Version history** opens older
versions read-only. Versions live next to each other in the plan's DynamoDB item collection; one
conditional transaction moves the `latest_version` pointer, so two revisions of the same version
can never both win.

## Slice 5a: read-only tools through AgentCore Gateway

```bash
./scripts/run-app.sh                    # tool code in-process, offline What's New sample, $0
./scripts/run-app.sh --cloud            # AgentCore Gateway (IAM), tool Lambda, live feed
./scripts/verify-slice-05a.sh           # every offline gate
```

Course search and a new AWS What's New lookup run behind an **AgentCore Gateway** (MCP, IAM
inbound authorization) that invokes one Lambda. The app signs MCP requests with its role, checks
the Gateway's tools against an allow-list, and gives the model two narrow tools; plans can show
**Recent AWS updates**, checked like citations. The app role no longer has `bedrock:Retrieve`.

## Slice 5b: a GitHub study log, posted only after approval

```bash
./scripts/run-app.sh                    # in-process fake GitHub, $0
./scripts/run-app.sh --cloud            # real issues in the sandbox repo (token in .env.github)
./scripts/verify-slice-05b.sh           # every offline gate
./scripts/cloud-study-log-check.sh      # AWS + GitHub: one real issue, about $0.03
```

The app has one write to the outside world: a GitHub "study log" issue.
- **The draft:** on a plan, **Draft study log** asks an agent with no tools for a short log.
  Code checks it: no `@mentions`, no HTML, no links other than the plan's own, no learner ID.
- **The approval:** the learner sees the exact text and target repository. Nothing is posted
  until **Approve and post**; the approval must repeat the draft's SHA-256.
- **The token:** the Gateway posts through an OpenAPI target, using a token held by an
  **AgentCore Identity** API-key credential provider. The app, the model, logs, traces and
  Terraform state never see the token.
- **No duplicates:** a conditional write, plus a marker in the issue body, mean double clicks
  and retries after a timeout never post twice. Every step is kept as an audit event.

## Slice 5c: choose the model, most expensive first

```bash
./scripts/run-app.sh --cloud            # live Price List prices; plans run on the chosen model
./scripts/cloud-model-check.sh          # one plan per catalog model, with cost
./scripts/verify-slice-05c.sh           # every offline gate
```

The plan form has a **Model** dropdown of 7 Bedrock models, 5 of them with open weights (Kimi
K2.5, DeepSeek v3.2, Mistral Large 3, Qwen3 235B, gpt-oss-120b).
- **Sorting:** by estimated cost per plan, from live AWS Price List prices, most expensive
  first.
- **One model per plan:** the plan, its next activity, revisions and study log all run on the
  chosen model, and the plan shows what it cost.
- **Why these 7:** each passed a probe for Converse tool use.
- **IAM:** the app role may invoke exactly these models, read from the same
  `model_catalog.json` the API uses.

## Slice 5d: plans shaped by the goal

```bash
./scripts/run-app.sh --cloud            # the plan's model picks the focus topic
./scripts/cloud-goal-check.sh           # 11 goal-shaped plans across 4 models, about $0.10
./scripts/verify-slice-05d.sh           # every offline gate
```

The AWS curriculum now branches: Memory, Gateway, Identity and Observability. For each goal, the
plan's model picks one curated focus topic, and code builds the path: that topic plus its
prerequisites. So "Learn AgentCore Gateway" gets 5 topics and "Remember user preferences" 4.
- **How the focus is picked:** with **Bedrock structured outputs** (Converse `outputConfig`,
  an `enum` of topic IDs). Nova 2 Lite and gpt-oss-120b don't support it, so they use Strands
  structured output instead.
- **Snapshots:** each plan version stores its own topics.
- **Revisions:** a revision with a new goal moves the path, and shows the topics added and
  removed.

## Working agreement

Each slice is a fully working vertical capability. We validate it before beginning the next slice.
