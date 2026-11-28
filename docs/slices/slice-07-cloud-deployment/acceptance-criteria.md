# Slice 7 acceptance criteria (approved by the owner, 2026-11-27)

The items marked *(D#)* are the proposed defaults in `learning-brief.md` section 11.

## AC-01: The agents on AgentCore Runtime *(D1, D3)*

- One runtime, `study-planner-agents`, from a direct-code zip (Python 3.13, arm64) in S3, with
  entry points `explain`, `choose` and `draft`.
- `explain` returns the same `ExplainerResult` as today, plus the passages it retrieved, so the
  API's citation checks and fallbacks run unchanged.
- One runtime session per plan (`runtimeSessionId`).

## AC-02: The API on Lambda *(D2, D3)*

- FastAPI unchanged on Lambda (arm64) through the Lambda Web Adapter, from a zip of production
  dependencies only.
- A function URL with `AWS_IAM` auth: an unsigned request gets 403.
- A timeout of 120 s, so a slow explanation falls back inside the API rather than being cut off.
- The API calls the Runtime when `AGENTS_BACKEND=runtime`, and runs the agents in-process otherwise
  (local, fake and tests).

## AC-03: Access before sign-in *(D4)*

- `scripts/cloud-proxy.sh` serves `localhost:8000`, signs each request with SigV4 using the
  owner's role, and forwards it to the function URL. The UI is unchanged.

## AC-04: Permissions *(D7)*

- **API role:** `InvokeAgentRuntime` on this runtime only, plus today's API permissions (table,
  guardrail, memory, prices, the models used by the one-shot pickers).
- **Agents role:** the catalog models, `InvokeGateway`, memory reads; no DynamoDB.
- **Least-privilege probes:** each role is allowed what it needs and denied the other's
  resources.

## AC-05: Observability *(D6)*

- The API's spans reach X-Ray through ADOT, and the Runtime's spans reach AgentCore
  observability. One plan request is one trace (`deploy-check` checks the trace ID).
- Log groups keep 7 days. The sanitizing exporter redacts secrets as it does locally.

## AC-06: Deploy and proof *(D5, D8)*

- `make deploy` builds both zips from the lock file, uploads them, applies Terraform to `dev`, and
  waits until the runtime is ready.
- `make deploy-check` passes against the cloud URL:
  - a curated plan, a typed-subject plan, a revision;
  - the next activity and a reaction;
  - a study-log draft, then a rejection;
  - a jailbreak goal 422.

  It reports the cold and warm latency.
- `./scripts/run-evals.sh --target cloud --model haiku` produces a scorecard through the hosted
  agents, committed beside the local baseline.
- The pay-per-use allow-list accepts every new resource. Idle cost is $0.

## AC-07: Tests

- **Coverage:** TDD at 100% backend coverage: the Runtime entry points, the Runtime client (with
  a fake), the backend switch, the proxy's signing, and the Terraform.
- **Offline gate:** `./scripts/verify-slice-07.sh` runs the earlier gates with no AWS calls.
