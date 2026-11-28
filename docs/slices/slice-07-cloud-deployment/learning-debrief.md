# Slice 7 learning debrief: the API on Lambda, the agents on AgentCore Runtime

- **Status:** built and verified on 2026-11-27; validated by the owner the same day.
- **In one line:** the API now answers from AWS Lambda, and the explainer, next-activity chooser
  and study-log drafter run in AgentCore Runtime. One command deploys both, the same acceptance
  journey passes in the cloud, and one trace follows a request across both services.

## 1. What was built

### 1.1 `POST /plans` in the cloud

```mermaid
sequenceDiagram
    autonumber
    participant U as UI on localhost 3000
    participant P as Signing proxy on localhost 8000
    participant L as FastAPI on Lambda
    participant G as Guardrails
    participant R as AgentCore Runtime
    participant M as Bedrock and the Gateway
    participant D as DynamoDB
    participant X as X-Ray

    U->>P: POST /plans
    P->>L: the same request, SigV4-signed for lambda
    L->>G: ApplyGuardrail INPUT, the goal
    L->>M: focus pick, one Converse call
    L->>R: InvokeAgentRuntime explain, learner session, traceparent in the payload
    R->>M: agent loop: model calls and course search through the Gateway
    R-->>L: explanation, passages retrieved, tokens, turns
    L->>L: citation checks against the passages, fallback if needed
    L->>G: ApplyGuardrail OUTPUT, each explanation
    L->>D: store the plan
    L-->>P: 201 plan
    P-->>U: 201 plan
    L-->>X: API spans, signed OTLP
    R-->>X: agent spans, same trace
```

### 1.2 `make deploy`

```mermaid
sequenceDiagram
    autonumber
    participant O as Owner
    participant K as scripts/package.sh
    participant T as Terraform
    participant S as S3 artifacts
    participant L as Lambda
    participant R as AgentCore Runtime

    O->>K: make deploy
    K->>K: uv export of the lock file, arm64 wheels for Python 3.13, fixed timestamps
    K-->>T: build/study-planner.zip, the same bytes for the same sources
    T->>T: plan, then the pay-per-use policy
    T->>S: upload the zip as a new object version
    T->>L: point the function at that version
    T->>R: point the runtime at that version
    O->>R: wait for READY, set its log retention to 7 days
```

### 1.3 The pieces

| Piece | What |
| --- | --- |
| `agent_runtime.py` | Wire format; `dispatch` (Runtime side); `RuntimeClient` and the Runtime explainer, chooser and drafter (API side); a session per learner |
| `agent_server.py`, `deploy/runtime_main.py` | The Runtime contract: `GET /ping`, `POST /invocations` on port 8080; continues the API's trace |
| `deploy/run.sh` | Lambda's entry point: uvicorn behind the Lambda Web Adapter |
| `providers.py` | `AGENTS_BACKEND=runtime` swaps in the Runtime agents; local and tests run in-process |
| `course_material_backend.py` | `gateway`: search only; uploads stay with the local admin app |
| `telemetry.py` | SigV4-signed OTLP straight to X-Ray, with a service name per component |
| `signing_proxy.py`, `cloud-proxy.sh` | The unchanged UI against the IAM-protected URL |
| `hosting.tf` | Artifacts bucket, the Lambda and its URL, the runtime, two roles |
| `package.sh`, `make deploy`, `deploy-check.sh` | One zip, one command, one journey |

## 2. Features and how they behaved

| Feature | What happened |
| --- | --- |
| The agent boundary | The API kept its checks and fallbacks: the Runtime returns the passages and updates it used, and the API checks citations against them as before |
| IAM-protected URL | An unsigned request gets 403; the proxy and `deploy-check` sign with SigV4 |
| One zip, no Docker | 30 MB zipped, 78 MB unpacked; reproducible, so a deploy without code changes changes nothing |
| First deploy | **The runtime process exited**: the API imports `study_planner_tools`, which was not packaged. A test now derives the packaged packages from the imports |
| Runtime log group | The runtime creates its own when it starts, so Terraform could not create it first; retention is set after each deploy |
| One trace | AgentCore did not hand `traceparent` to the container as a header, so the Runtime's spans started new traces. The API now also sends it in the payload: one trace, two services |
| CORS through the proxy | A browser preflight got 405 until the proxy forwarded the `Access-Control-Request-*` headers |
| Sessions | One Runtime session per learner (a hash of the learner ID, never the ID itself): warm for that learner, never shared |

## 3. Walkthrough: how the slice went

1. Built the agent boundary test-first. The Runtime and API sides meet only in JSON, so both were
   tested without AWS.
2. Packaged once for both targets and checked the bundle: arm64 binaries, reproducible.
3. Applied: 16 resources, the policy passed. The runtime failed to start on a missing package,
   which was fixed with a guard test.
4. `deploy-check`: every step passed except the shared trace. Fixed by carrying the context in
   the payload.
5. The 6a evaluation ran through the hosted agents.

## 4. Measured

*(See `implementation-evidence.md` for the full numbers.)*

| | Local (6a, 6b) | Cloud (Slice 7) |
| --- | --- | --- |
| A plan, Haiku | about 9 to 10 s | 11 to 14 s first, 9 s warm |
| A cold start | none | 3.6 to 3.8 s on the first request after idle |
| Next activity | about 2 to 3 s | 2.7 s |
| A blocked goal | 0.57 s | 0.5 to 0.7 s |
| Idle cost | $0 | $0 |

## 5. Ideas to keep

- **Move the loop, keep the checks.** The agents moved, while the decisions about what a learner
  sees (citations, fallbacks, guardrails) stayed in the API. The Runtime returns evidence, not
  verdicts.
- **A boundary in plain data is testable.** JSON in, JSON out: the wire format, dispatch and
  client all ran at 100% coverage before anything was deployed.
- **Reproducible artifacts make deploys honest.** Fixed timestamps mean "no change" really means
  no change.
- **Test what you package, not just what you wrote.** The code was correct, and the zip was
  missing a package.
- **Don't rely on a platform to forward context.** Carry the trace in the payload as well.
- **Serverless has a cost: the cold start.** About 3.7 s after idle, which 6c can address.

## 6. What changes in production (Slice 8)

- The proxy goes away: Cognito sign-in and a hosted UI, then `prod` from the same Terraform.
- A function URL has no built-in throttling. Slice 8 adds limits with the sign-in.
- GitHub Actions (Slice 7b) will run `make deploy` and `deploy-check` through OIDC.

## 7. Check your understanding

1. Why does the API, not the Runtime, decide whether a citation is valid?
2. What does `AGENTS_BACKEND=runtime` change, and why do the tests not need AWS?
3. Why a function URL rather than API Gateway for this API?
4. Why is the Runtime session a hash of the learner ID?
5. The first deploy's runtime exited at start. What was missing, and how does the slice stop it
   from happening again?

## 8. Hands-on exercise

Change the explainer's prompt version, run `make deploy`, and watch two things: only the zip
changes in the plan, and `deploy-check` shows the new trace in X-Ray, with spans from
`study-planner-agents` carrying the new `prompt.version`.

## 9. What the next slices build on

- **7b GitHub Actions:** `make deploy` and `make deploy-check` run as they are, with OIDC roles.
- **8 Hosted release:** the API URL, the roles and the artifact versions; `prod` from the same code.
- **6c reliability:** the 3.7 s cold start, the Haiku quota, retries for Runtime calls.
- **6d operations:** spans from both services in one trace, ready for dashboards.
