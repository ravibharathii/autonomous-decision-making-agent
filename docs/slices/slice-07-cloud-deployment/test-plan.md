# Slice 7 test plan

Written after approval (2026-11-27). Every test is written before the code that makes it pass.
Backend coverage stays at 100%. Frontend code does not change in this slice.

| Area | What the tests prove | AC |
| --- | --- | --- |
| Wire format (`tests/unit/test_agent_runtime.py`) | Each request (explain, choose, draft) survives JSON both ways. Results carry tokens, turns, the passages retrieved and the updates returned. Agent errors travel as names and are raised again as the same exceptions | AC-01 |
| Dispatch (Runtime side) | `dispatch` builds the agent set for the requested model, runs the explainer with a course search bound to the subject (or no tools), the chooser over the progress snapshot, and the drafter. An unknown agent or model is an error answer, never a crash | AC-01 |
| Runtime server (`agent_server.py`) | `GET /ping` is healthy. `POST /invocations` returns the dispatched JSON | AC-01 |
| Runtime client (API side) | `InvokeAgentRuntime` gets the runtime ARN, a session per learner (at least 33 characters), the trace parent and the JSON payload. The explainer fills the API's course search and updates lookup from the answer, so citation checks run unchanged. Errors and timeouts become the usual fallbacks | AC-01, AC-02 |
| Backend switch (`test_providers.py`) | `AGENTS_BACKEND=runtime` with `AGENT_RUNTIME_ARN` gives Runtime agents. In-process remains the default. A missing ARN stops startup | AC-02 |
| Learner session (`test_agent_runtime.py`) | The API sets the session from `X-Learner-Id`; two learners get two sessions | AC-01 |
| Course material `gateway` backend | Search through the Gateway. Uploads and ingestion refuse (admin stays local). No admin credentials needed | AC-02 |
| Tracing (`test_telemetry.py`) | `OTEL_EXPORTER_SIGV4_SERVICE=xray` signs OTLP exports with SigV4 for the X-Ray endpoint, behind the same sanitizer | AC-05 |
| Signing proxy (`tests/unit/test_signing_proxy.py`) | Forwards method, path, query, body and allowed headers; signs with SigV4 for `lambda`; returns the upstream status, headers and body; answers CORS preflight | AC-03 |
| Terraform (`tests/infra/test_deploy_terraform.py`) | Lambda arm64 Python 3.13 with the adapter layer v30, 120 s timeout, function URL `AWS_IAM`. Runtime from S3 code with `runtime_main.py`. Two roles with least privilege (API: InvokeAgentRuntime on this runtime; agents: models and Gateway, no DynamoDB). 7-day log groups. The allow-list accepts the new types | AC-02, AC-04, AC-06 |
| Packaging (`tests/infra/test_packaging.py`) | The scripts install production dependencies only, for `manylinux2014_aarch64` and Python 3.13, binary wheels only, from the lock file | AC-06 |
| Cloud (`scripts/deploy-check.sh`) | The acceptance journey through the signed URL, an unsigned request 403, cold and warm latency, one trace ID across Lambda and Runtime | AC-02, AC-05, AC-06 |
