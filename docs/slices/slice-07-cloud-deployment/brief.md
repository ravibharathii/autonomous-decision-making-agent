# Slice 7 brief: the API on Lambda and the agents on AgentCore Runtime

- **Status:** approved by the owner (2026-11-27), with D1 to D8; built and verified on
  2026-11-27, validated by the owner the same day.
- **Documents:**
  - `learning-brief.md` and `acceptance-criteria.md` (approved);
  - `test-plan.md`;
  - `implementation-evidence.md` and `learning-debrief.md`.

## Problem and user

- **User:** the owner, today; learners from Slice 8.
- **The problem:** the API and its agents run only on the owner's laptop, with a 1-hour role
  session. Nothing works while the laptop is off, and cold starts, quotas and cost per request in
  the cloud are unknown.
- **Outcome:** the API runs on Lambda and the agents on AgentCore Runtime, deployed by one
  command, costing $0 idle, and proven by the same acceptance journey and evaluation as local.

## Journey

- **Starts** when the owner runs `make deploy`.
- **Ends** with `make deploy-check` passing against the cloud URL, and the UI (still local in
  Slice 7) working through the signing proxy.
- **Failure:** a Runtime error or timeout gives the labelled fallback. A failed deploy is rolled
  back by applying the previous artifact versions.

## Scope

**In scope:**
- packaging the API (a Lambda zip with the Web Adapter) and the agents (a Runtime direct-code
  zip);
- Terraform for the Lambda and its function URL (IAM auth), the agent runtime, two roles, log
  groups and tracing;
- the explainer, chooser and drafter called through `InvokeAgentRuntime`, with the API's checks
  and fallbacks unchanged;
- the signing proxy, `make deploy`, `make deploy-check`, and evaluations against the cloud;
- least-privilege probes for both roles.

**Out of scope:**
- the hosted UI, sign-in, `prod`, release and rollback (Slice 8);
- retries and cold-start work (6c);
- dashboards (6d);
- containers, a VPC, a custom domain.

## Where the data lives and moves

```mermaid
flowchart LR
    UI["UI on your machine"] -->|"1. HTTP"| PX["Signing proxy"]
    PX -->|"2. signed HTTPS"| API["FastAPI on Lambda"]
    API -->|"3. InvokeAgentRuntime"| RT["Agents on AgentCore Runtime"]
    RT <-->|"4. models and tools"| AI["Bedrock and the Gateway"]
    API <-->|"5. plans, memory, guardrail"| ST["DynamoDB, Memory, Guardrails"]
    API -.->|"traces"| OBS["CloudWatch and X-Ray"]
    RT -.->|"traces"| OBS
```

| Who | Action | Result |
| --- | --- | --- |
| Owner | `make deploy` | Lambda and Runtime updated, ready |
| Owner | `make deploy-check` | Acceptance journey passes in the cloud, with latencies |
| Owner | The UI through the proxy | The same app, served from AWS |

## Data ownership and persistence

- **No new store:** plans, progress, logs, memory and resources stay where they are.
- **Artifacts:** two versioned zips (API and agents) in S3, referenced by Terraform.

## Risks

1. **Cold starts** make the first request slow: measured here, addressed in 6c.
2. **Package size:** the Lambda unzipped limit is 250 MB, so only production dependencies are
   packaged.
3. **Tracing across Lambda and Runtime** may need the trace context passed by hand: verified by
   `deploy-check`.
4. **Runtime pricing generation** (v1 or v2 rates): measured from the bill and usage.
