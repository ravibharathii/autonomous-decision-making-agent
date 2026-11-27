# Slice 7 learning brief: the API on Lambda and the agents on AgentCore Runtime

- **Status:** approved by the owner on 2026-11-27, with the defaults D1 to D8. GitHub Actions
  (CI on every pull request; build, plan, approve, apply and deploy-check through OIDC) is a
  separate **Slice 7b**, right after this one (owner decision).
- **Owner decisions, 2026-11-27:**
  - host everything in the cloud **next**, before 6c (reliability) and 6d (operations);
  - **two slices:** 7 hosts the API and the agents, 8 hosts the UI with sign-in, release and
    rollback;
  - the agents run on **AgentCore Runtime**.
- **Why now:** everything but the API already runs in AWS (Bedrock, Guardrails, DynamoDB, the
  Knowledge Base, Memory, the Gateway, Identity). The API and its agents still run on your laptop
  with a 1-hour role session. 6c and 6d are more useful against the hosted app, where cold starts,
  quotas and dashboards are real.
- **Builds on:** the baseline Terraform and least-privilege roles (3a, 5a, 6b), the AgentCore
  Gateway and Identity (5a, 5b, 5f), Memory (4), the evaluation (6a), and Guardrails (6b).

## 1. What you will be able to do at the end

- **Use the app with nothing running on your machine except the UI.** The API answers from AWS
  Lambda, and the explainer, next-activity chooser and study-log drafter run in AgentCore Runtime.
- **Deploy with one command.** `make deploy` packages the API and the agents, uploads them, and
  applies Terraform. `make deploy-check` runs the acceptance journey against the cloud URL.
- **See a request cross three services in one trace:** Lambda, then AgentCore Runtime, then
  Bedrock and the Gateway, in CloudWatch (GenAI Observability and X-Ray).
- **Explain the main ideas:**
  - serverless hosting and why it costs $0 idle (ADR 0002);
  - the AgentCore Runtime contract (`/invocations`, `/ping`, sessions, microVM isolation);
  - a Lambda function URL versus API Gateway, and timeouts;
  - IAM auth on a URL and request signing (SigV4);
  - cold starts, and packaging for arm64;
  - which code moves and which stays (the "agent boundary").

## 2. Features and concepts

### The agent boundary *(D1)*

| Stays in the API (Lambda) | Moves to AgentCore Runtime |
| --- | --- |
| Routes, validation, the guardrail checks (6b) | **The explainer**: the agent loop with course search and What's New tools through the Gateway |
| Deterministic planning, minutes, revisions | **The next-activity chooser**: reads the learner's remembered preferences |
| Citation checks and labelled fallbacks (they decide what is shown) | **The study-log drafter** |
| The focus picker, curriculum generator and resource picker: one structured Converse call each, no loop | |
| DynamoDB, Memory reads and writes, prices | |

- **Why this split:** the three Strands agents are the agentic parts, with tool loops and longer
  runs. The one-shot structured calls gain nothing from a separate runtime.
- **The contract stays the same:** the API sends the same `ExplanationRequest` it builds today,
  and the Runtime returns the same `ExplainerResult` plus the passages it retrieved, so the API's
  citation checks and fallbacks are unchanged.
- **One Runtime, three entry points:** a single agent runtime, `study-planner-agents`, with an
  `agent` field (`explain`, `choose`, `draft`). It is one deployable and one role, with
  per-learner sessions (`runtimeSessionId` per plan).

### Hosting the API *(D2, D3)*

| Option | For | Against | Proposal |
| --- | --- | --- | --- |
| **Lambda with a function URL** | Pay per request, $0 idle; up to 15 minutes per request; FastAPI unchanged through the Lambda Web Adapter | No built-in throttling; a cold start after idle | **Use** |
| Lambda behind API Gateway (HTTP API) | Throttling, routes, JWT authorizers | **Cuts requests at 30 s**, and plans can take up to 90 s | No |
| ECS Fargate or App Runner | No cold start | Bills while idle (ADR 0002) | No |

**Packaging *(D3)*:** zip files, no Docker.
- The **API** is a zip for Lambda (arm64), with the **Lambda Web Adapter** layer so uvicorn runs
  as usual.
- The **agents** are a zip in S3 for AgentCore Runtime's **direct code deployment** (Python 3.13,
  arm64 wheels).
- Containers would need Docker and an ECR repository (storage billed monthly). Zips are simpler
  and enough for pure-Python code.

### Who may call the API in Slice 7 *(D4)*

There is no sign-in until Slice 8, so the URL must not be public:
- the function URL uses **`AWS_IAM` auth**, so every request must be signed by a role allowed to
  `lambda:InvokeFunctionUrl`;
- **a local signing proxy** (`scripts/cloud-proxy.sh`) listens on `localhost:8000` and signs
  each request with your role, so the UI needs no change and keeps calling `localhost:8000`;
- the acceptance scripts sign their requests the same way.

Slice 8 replaces this with Cognito sign-in and a hosted UI.

### Environments *(D5)*

- The existing baseline becomes **`dev`**: same table, Knowledge Base, Memory, Gateway and
  guardrail. The Lambda and Runtime are added to it.
- **`prod`** is created in Slice 8 with the release, as a second Terraform state from the same
  code (`ENV=prod make deploy`). Two environments of idle-free resources cost nothing extra
  until used.

### Observability in the cloud *(D6)*

- **Lambda:** OpenTelemetry through the AWS Distro (ADOT) layer, exporting to X-Ray
  (Transaction Search), where local runs already send spans.
- **Runtime:** AgentCore's built-in observability (CloudWatch GenAI Observability), with the
  trace context passed from the API so one request is one trace.
- **Langfuse** stays a local tool. Sending hosted traces to Langfuse would need a hosted Langfuse
  (an always-on cost) or a third-party SaaS, so it is left out.
- The sanitizing exporter (ADR 0003) stays in front of every exporter: no keys in traces.

### Permissions *(D7)*

- **API role (Lambda):** today's `study-planner-app` permissions, minus the agents' model calls
  where only agents make them, plus `bedrock-agentcore:InvokeAgentRuntime` on this runtime only.
- **Agents role (Runtime):** the catalog models, `InvokeGateway`, Memory reads, and nothing on
  DynamoDB.
- **Your role:** `lambda:InvokeFunctionUrl` for the proxy.
- The least-privilege probes gain one block per role.

### Deployment and proof *(D8)*

- `make deploy`: build both zips (pinned, locked dependencies), upload the agents' zip to the
  existing documents bucket under `artifacts/`, `terraform apply`, wait for the runtime to be
  ready.
- `make deploy-check` is the acceptance journey against the cloud URL through the signed path:
  - create a plan (curated and typed subject);
  - revise it;
  - suggest the next activity, and react;
  - draft a study log, then reject it;
  - blocked goal 422;
  - plus the cold-start and warm latency.
- `./scripts/run-evals.sh --target cloud` runs the 6a evaluation through the hosted agents, so the
  baseline is comparable.

## 3. Data flow

```mermaid
flowchart LR
    subgraph Laptop["Your machine (until Slice 8)"]
        UI["Next.js UI"]
        PX["Signing proxy on localhost 8000"]
    end

    subgraph AWS["AWS us-east-2, environment dev"]
        FU["Lambda function URL, IAM auth"]
        API["FastAPI on Lambda, arm64"]
        RT["AgentCore Runtime: explain, choose, draft"]
        GR["Bedrock Guardrails"]
        BR["Bedrock models"]
        GW["AgentCore Gateway and tools"]
        DB["DynamoDB"]
        MEM["AgentCore Memory"]
        XR["CloudWatch and X-Ray"]
        S3["S3 artifacts"]
    end

    UI -->|"1. HTTP"| PX
    PX -->|"2. SigV4-signed HTTPS"| FU
    FU --> API
    API <-->|"3. ApplyGuardrail"| GR
    API <-->|"4. plans and progress"| DB
    API -->|"5. InvokeAgentRuntime, session per plan"| RT
    RT <-->|"6. model calls"| BR
    RT <-->|"7. course search, updates, GitHub"| GW
    RT <-->|"8. preferences"| MEM
    API <-->|"one-shot pickers"| BR
    S3 -.->|"agents zip"| RT
    API -.->|"traces"| XR
    RT -.->|"traces"| XR
```

| Who | Command | What it does |
| --- | --- | --- |
| Owner | `make deploy` | Package, upload, apply, wait until ready |
| Owner | `./scripts/cloud-proxy.sh` then `npm run dev` | The local UI against the hosted API |
| Owner | `make deploy-check` | The acceptance journey and latencies against the cloud |
| Owner | `./scripts/run-evals.sh --target cloud` | The 6a scorecard through the hosted agents |

## 4. Flow of one plan in the cloud (draft)

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant P as Signing proxy
    participant L as FastAPI on Lambda
    participant G as Guardrails
    participant R as AgentCore Runtime
    participant M as Bedrock and Gateway
    participant D as DynamoDB

    B->>P: POST /plans
    P->>L: POST /plans, SigV4-signed
    L->>G: ApplyGuardrail INPUT, the goal
    G-->>L: allowed
    L->>M: focus pick, one Converse call
    L->>R: InvokeAgentRuntime explain, session plan ID, trace context
    R->>M: agent loop with course search
    M-->>R: answer
    R-->>L: explanation, retrieved passages, tokens, turns
    L->>L: citation checks, fallback if needed
    L->>G: ApplyGuardrail OUTPUT, each explanation
    L->>D: store the plan
    L-->>P: 201 plan
    P-->>B: 201 plan
```

## 5. Where it sits, and what we leave out

Left out of 7, and planned:
- the hosted UI, Cognito sign-in, `prod`, release and rollback (Slice 8);
- retries, quotas and the cold-start work (6c), measured here first;
- dashboards and alerts (6d).

Left out entirely: containers and ECR, a VPC (all services are AWS APIs over HTTPS), a custom
domain.

## 6. Alternatives and trade-offs

| Option | For | Against | Proposal |
| --- | --- | --- | --- |
| API on Lambda, agents on Runtime | $0 idle, managed agent sessions, the roadmap's AgentCore learning | Two deployables, a network hop | **Use** (owner decision) |
| Everything in one Lambda | Simplest | Skips AgentCore Runtime | No (owner decision) |
| The whole FastAPI app inside AgentCore Runtime | One deployable | Runtime is an agent contract (`/invocations`), not a REST API host | No |

## 7. Cost (ADR 0002)

| Item | Estimate |
| --- | --- |
| Lambda, arm64, 1 GB, about 15 s per plan (mostly waiting on the Runtime) | about $0.0002 a plan |
| AgentCore Runtime: active CPU and peak memory for about 10 s | about $0.0003 to $0.0006 a plan (v1 or v2 rates; to be measured) |
| S3 for the agents zip (about 60 MB) | under $0.01 a month |
| CloudWatch logs (7-day retention) | cents a month at this volume |
| Idle | **$0** |
| The slice's cloud runs (deploys, the acceptance journey, one evaluation) | about $0.50, mostly Bedrock |

Bedrock itself is unchanged: about $0.02 a plan on Haiku.

## 8. Security, privacy and failure modes

- **No public endpoint:** IAM auth on the URL; only your role and the proxy can call it.
- **No secrets in Lambda or Runtime settings:** the keys stay in AgentCore Identity; settings hold
  resource IDs only.
- **Roles split:** the API cannot call the agents' tools directly; the agents cannot touch the
  plan table.
- **Failures:**

  | Case | Result |
  | --- | --- |
  | The Runtime errors or times out | The labelled baseline fallback, as today (`model_error`, `timeout`) |
  | A cold start | A slower first request, measured by `deploy-check`; fixed in 6c if needed |
  | A bad deploy | `terraform apply` of the previous zip versions (both are versioned); a proper rollback comes in Slice 8 |

## 9. What to observe while we build

- One trace from Lambda into the Runtime and on to Bedrock.
- The cold-start and warm latencies of a plan, against local.
- The Runtime's session isolation: two plans, two sessions.

## 10. Read first

- [AgentCore Runtime direct code deployment](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-get-started-code-deploy.html)
- [Lambda function URLs](https://docs.aws.amazon.com/lambda/latest/dg/urls-configuration.html)
- [AgentCore pricing](https://aws.amazon.com/bedrock/agentcore/pricing/)

## 11. Decisions for the owner

| # | Question | Proposed default |
| --- | --- | --- |
| D1 | What moves to the Runtime | The explainer, chooser and drafter (the Strands agents), in one runtime with three entry points; one-shot pickers, guardrails, validation and storage stay in the API |
| D2 | API hosting | Lambda (arm64) with the Lambda Web Adapter and a function URL, not API Gateway (30 s limit) |
| D3 | Packaging | Zips, no Docker: Lambda zip plus layer; Runtime direct code deployment from S3 |
| D4 | Access before sign-in | `AWS_IAM` auth on the URL; a local signing proxy on `localhost:8000` so the UI is unchanged |
| D5 | Environments | Today's baseline becomes `dev`; `prod` in Slice 8 from the same Terraform |
| D6 | Observability | ADOT to X-Ray from Lambda, AgentCore observability in the Runtime, one trace; Langfuse stays local |
| D7 | Permissions | Separate API and agents roles, each least privilege; probes for both |
| D8 | Proof | `make deploy`, `make deploy-check` (the acceptance journey and latencies), and the 6a evaluation through the hosted agents |
