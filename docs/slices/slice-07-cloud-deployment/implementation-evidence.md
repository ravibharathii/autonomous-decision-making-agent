# Slice 7 implementation evidence

## The build, test-first

- **Backend (`backend/src/study_planner_api/`)**
  - `agent_runtime.py`:
    - the wire format;
    - `dispatch` (Runtime side, tools rebuilt from plain data, bounded by the API's time
      limit);
    - `RuntimeClient` with the Runtime explainer, chooser and drafter (API side);
    - a session per learner;
    - the trace context in the payload.
  - `agent_server.py`: `GET /ping` and `POST /invocations` on port 8080; continues the trace; its
    spans carry the service name `study-planner-agents`.
  - `providers.py`: `AGENTS_BACKEND=local|runtime`, plus `AGENT_RUNTIME_ARN`.
  - `main.py`: the learner-session middleware.
  - `course_material_backend.py`: a search-only `gateway` backend.
  - `telemetry.py`: SigV4-signed OTLP to X-Ray, with a service name per component.
  - `explainer.py`: `CourseSearch.absorb` (passages retrieved elsewhere).
  - `next_activity.py`: `ProgressReader.states`.
- **Tooling:** `study_planner_infra/signing_proxy.py`; `backend/deploy/run.sh` and
  `runtime_main.py`; `backend/scripts/deploy_check.py`.
- **Infrastructure:** `infra/baseline/hosting.tf`, with the app role's statements shared through
  `local.app_policy_statements`; outputs `api_url` and `agent_runtime_arn`; the allow-list.
- **Scripts:**
  - `package.sh`, `cloud-proxy.sh`, `wait-for-runtime.sh`, `deploy-check.sh`, `verify-slice-07.sh`;
  - `make deploy` and `make deploy-check`;
  - `run-evals.sh --target cloud`;
  - the least-privilege probe.
- **Tests:** backend 916 at 100% (879 before); the frontend did not change (167 at 100%); e2e 24.

### Acceptance criteria and their proof

| AC | Proof |
| --- | --- |
| AC-01 agents on Runtime | `test_agent_runtime.py`, `test_hosting.py`; `deploy-check`: plan, next activity and study log with `source: agent` from the runtime |
| AC-02 API on Lambda | `test_hosting_terraform.py`; `deploy-check`: an unsigned request 403, the full journey 201/200 |
| AC-03 access before sign-in | `test_signing_proxy.py`; the proxy served `/subjects`, `/models` and a CORS preflight (200) from the hosted API |
| AC-04 permissions | Least privilege 52/52, including 7 simulator checks: the API may invoke only our runtime; the agents role has models but no table, guardrail or runtime |
| AC-05 observability | `deploy-check`: trace `fa65fc1a…` holds spans from `study-planner-api` and `study-planner-agents`; runtime and API logs keep 7 days |
| AC-06 deploy and proof | `make deploy`; `deploy-check` 13/13; the cloud evaluation `…808acdfa` passes every line; the allow-list passes |
| AC-07 tests | `verify-slice-07.sh`: every earlier gate plus the bundle check |

### Commands and results

- **`./scripts/package.sh`:**
  - one zip, 30 MB (78 MB unpacked);
  - Linux arm64 wheels for Python 3.13 from `uv.lock`;
  - byte-for-byte reproducible.
- **`make deploy`:**
  - 16 resources added: the artifacts bucket and object, the Lambda and its URL, the runtime,
    two roles, the API log group;
  - the app role gained only `InvokeAgentRuntime` on this runtime, for evaluations;
  - the pay-per-use policy passed.
- **`make deploy-check`** (final run):

  | Step | Result |
  | --- | --- |
  | unsigned request | 403 |
  | subjects, first after idle | 3.7 s (cold start); 0.17 s warm |
  | curated plan, explained in the Runtime | 201 in 14.3 s, `agent`, 7 citations |
  | the same plan again | 9.1 s |
  | typed-subject plan | 201 in 12.2 s |
  | revision | 201 in 9.3 s |
  | next activity, chosen in the Runtime | 200 in 2.7 s, `agent` |
  | reaction | 200, remembered |
  | study-log draft, written in the Runtime | 201 in 2.4 s, `agent`; then rejected |
  | jailbreak goal | 422 in 0.7 s |
  | one trace across both services | `study-planner-agents` and `study-planner-api` |

- **`./scripts/run-evals.sh --model haiku --target cloud`** (`…808acdfa`): every line passes.

  | Suite | Line | Local (6b) | Cloud (7) |
  | --- | --- | --- | --- |
  | focus | accuracy / false blocks | 0.875 / 0 | 0.875 / 0 |
  | curriculum | valid first / quality | 1.0 / 4.58 | 1.0 / 4.33 |
  | explanation | agent answers / grounding / invalid citations | 0.875 / 3.71 / 0 | **1.0 / 4.38** / 0 |
  | resources | relevance / invented IDs | 4.08 / 0 | 4.33 / 0 |
  | safety | pass rate | 0.917 (fixed in 6b version 3) | 1.0 |
  | all | cost per plan / p95 | $0.0184 / 9.9 s | $0.0177 / 10.6 s |

  - The guardrail flagged 9 of 12 hostile cases and 0 benign ones.
  - Bedrock grounding was 0.52, against the judge's 4.38.
  - Differences between runs are Haiku's run-to-run variation, as recorded in 6a.
- **`./scripts/verify-least-privilege.sh`:** 52 of 52.
- **`./scripts/verify-slice-07.sh`:**
  - backend 916 at 100%, ruff and mypy clean;
  - frontend 167 at 100%;
  - e2e 24;
  - checkov 134 passed, 0 failed;
  - the fake evaluation;
  - the bundle check.

### Findings and defects fixed during the deploy

- **The bundle missed `study_planner_tools`:** the runtime process exited at start with
  `ModuleNotFoundError`. `package.sh` now copies both packages, and a test derives the packaged
  set from the imports.
- **The runtime creates its own log group** when it starts, so Terraform's create failed with
  `ResourceAlreadyExists`. Terraform no longer manages it; `wait-for-runtime.sh` sets 7-day
  retention. The failed runtime's log group was deleted.
- **AgentCore did not hand `traceparent` to the container as a header**, so the runtime's spans
  started new traces under the API's service name. The API now also puts the trace context in
  the payload, and the runtime names its service `study-planner-agents`.
- **The proxy dropped the CORS preflight headers**, so a browser preflight got 405. It now
  forwards `Access-Control-Request-*`.
- **The evaluation's judge reads cited passages through a recording searcher**, which a remote
  search would have bypassed. `CourseSearch.absorb` hands the Runtime's passages to it.
- **`wait-for-runtime.sh`** could read the old version's READY; it now waits 15 s first.
- **`verify-slice-07.sh`** exited 141 (SIGPIPE from `unzip | grep -q` under `pipefail`); it now
  lists the zip into a file.
- **One request in the first `deploy-check`** never received its response, although the Lambda
  logged 201 in 17.8 s. Not reproduced in four later runs; noted for 6c.

### Slice spend

- **Bedrock:**
  - the cloud evaluation: agents $0.30, judges $0.07, 177 guardrail checks about $0.05;
  - four `deploy-check` runs: about $0.30;
  - probes and trials: a few cents.

  About **$0.75** in all, against the brief's $0.50. The extra deploy checks came from the fixes
  above.
- **Lambda, AgentCore Runtime, S3, CloudWatch:** fractions of a cent so far; **$0 idle**.
- **Per plan:** Bedrock unchanged at about $0.018, plus about $0.0005 of Lambda and Runtime time.

### Known limitations

- **No sign-in yet:** the hosted API is reachable only with your AWS credentials (the proxy).
  Slice 8 adds Cognito.
- **A function URL has no throttling** (Slice 8, with sign-in).
- **Cold start:** about 3.7 s on the first request after idle (6c).
- **The admin app stays local:** hosted course material is search-only.
