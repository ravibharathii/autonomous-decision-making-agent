# Slice 3a: AWS infrastructure baseline and end-to-end observability

- Status: Validated by the owner on 2026-11-16; infrastructure remains deployed.
- Depends on: Slice 2 (validated, commit `468ab8c`).
- Decisions: ADR 0002, ADR 0003, learning brief section 9.

## User outcome

As the owner, I create a plan in the local app and can follow that exact request end to end, in
Langfuse locally and in CloudWatch / X-Ray in AWS: the API request and response, the agent run,
each Bedrock call with its prompt, response and tokens, the validation decision, and the DynamoDB
write. The AWS resources involved are created by Terraform, the app uses a least-privilege role,
and the build refuses infrastructure that would cost money while idle.

## End-to-end flow

1. `make cloud-up` bootstraps Terraform state (first time only) and applies the baseline.
2. `./scripts/run-slice-03a.sh --cloud` starts DynamoDB Local (unused in this mode), the
   OpenTelemetry Collector, Langfuse, the API under the `study-planner` AWS profile, and the UI.
3. The learner creates a plan. The API calls Bedrock through the assumed role and writes to the
   AWS DynamoDB table.
4. The app sends spans over OTLP to the collector, which forwards them to Langfuse and, signed with
   SigV4, to the X-Ray OTLP endpoint.
5. The owner opens the trace in Langfuse and in the CloudWatch console using the correlation ID.
6. `make cloud-down` removes everything except the state bucket.

## Implementation boundary

- `infra/bootstrap/`: S3 state bucket (versioned, encrypted with S3-managed keys, public access
  blocked), local state.
- `infra/baseline/`: S3 backend with native locking; DynamoDB table; IAM role and policy; AWS
  Budget; Transaction Search and the `aws/spans` log group with 7-day retention; default tags.
- `infra/policy/`: a Python check over `terraform show -json` output that allows only approved
  pay-per-use resource types.
- Backend: OpenTelemetry setup (Strands telemetry, FastAPI and botocore instrumentation), custom
  spans for planner and validation, content switch and secret redaction, `DATA_BACKEND` switch.
- `compose.yaml`: OpenTelemetry Collector and Langfuse services (pinned versions).
- Makefile targets: `cloud-up`, `cloud-down`, `infra-check`.

## Explicitly excluded

- Deploying the app to AWS (Slice 7); course material and retrieval (Slice 3b).
- Alerts, dashboards, evaluation, Guardrails (Slice 6).
- Bedrock model invocation logging (considered in Slice 6).
- Multi-environment separation (Slice 7).

## Risks and controls

| Risk | Control |
| --- | --- |
| Idle cost creep | Allow-list policy in `make infra-check`; 7-day retention; Budget alert at $5 |
| Over-broad permissions | Role limited to one model profile and its regions, one table, span export; negative test |
| Learner data in traces | ADR 0003: 7-day retention, `TRACE_CONTENT` switch, owner-only account |
| Secrets in traces | Redaction plus an automated test over exported spans |
| Telemetry outage breaks plans | Non-blocking batch export; test with the collector stopped |
| Leaked local Langfuse credentials | Generated into a git-ignored `.env`; never committed |
| State lock or drift | Native S3 locking; `terraform plan` shows drift before apply |
