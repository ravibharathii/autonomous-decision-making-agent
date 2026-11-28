# Slice 3a implementation evidence

- Date: 2026-11-15/16 (UTC 2026-11-16)
- Branch: `slice-03a-aws-baseline-observability`
- Acceptance criteria approved by the owner on 2026-11-15.
- Tools: Terraform 1.15.8, AWS provider 6.73.0, checkov 3.4.5, OpenTelemetry SDK 1.45.2,
  OpenTelemetry Collector contrib 0.165.0, Langfuse 4.79.0.

## TDD cycles

| Cycle | Scope | Red observed | Green |
| --- | --- | --- | --- |
| 1 | Allow-list policy (AC-02) | `ModuleNotFoundError: study_planner_infra` | 10 tests, 100% |
| 2 | Telemetry, tracing, content and secret controls, data switch (AC-04/05/06/07) | `ModuleNotFoundError: study_planner_api.telemetry` | 89 tests, 100% |
| 3 | Tool-call content leak with `TRACE_CONTENT=false` (defect) | `gen_ai.tool.call.arguments` still present | 90 tests |
| 4 | Flush pending spans on shutdown (defect) | `assert [] == [True]` | 91 tests, 100% |
| — | DynamoDB span integration test | Not observed: instrumentation already existed, passed on first run | — |

## Final offline verification

Final run on 2026-11-16, after defect 7 and the subject-change reset:
`./scripts/verify-slice-03a.sh` exit 0. Checkov 25 passed, 0 failed, 9 skipped (fewer than below
because the reserved `aws/spans` log group left Terraform); backend 95 tests, 583/583 statements and
108/108 branches; frontend 22 tests at 100%; Chromium 5 passed, 1 skipped; Langfuse trace
`dcd92efbe836b975e6c176bbef2460a8` contains the API, planner, agent, validation and DynamoDB spans.

First run, before the AWS deployment: `./scripts/verify-slice-03a.sh` exit 0 (no AWS calls or cost).

- `make infra-check`: `terraform fmt`, `validate` (bootstrap and baseline), checkov 26 passed,
  0 failed, 11 skipped with documented reasons (no customer-managed KMS keys, 7-day retention,
  no paid replication or access logging on the state bucket, X-Ray actions without resource-level
  permissions).
- Backend: ruff, strict mypy, 91 tests, 563/563 statements and 104/104 branches (100%).
- Frontend: lint, typecheck, npm audit (0 vulnerabilities), 19 tests at 100%, production build.
- Chromium: 5 passed, 1 skipped (opt-in real model).
- Langfuse check: the browser journey's trace contains the API, planner, agent, validation and
  DynamoDB spans.

## AWS deployment (owner-approved)

- `make cloud-bootstrap`: 6 resources (state bucket, versioning, SSE-S3, public access block,
  lifecycle, HTTPS-only policy).
- `make cloud-plan`: 9 to add, 0 to change, 0 to destroy; pay-per-use policy passed.
- `make cloud-apply`: 5 created, then failed on `aws_cloudwatch_log_group.spans` with
  `InvalidParameterException`. Defect 1 below. After the fix, 3 more created. The X-Ray trace
  segment destination took 6 min 6 s to become ACTIVE.
- Re-run of `make cloud-plan`: **No changes** (AC-01 repeatable).

Resources now in us-east-2: S3 state bucket; DynamoDB `study-planner` (on demand, PITR); IAM role
and inline policy `study-planner-app`; log group `/aws/application-signals/data` (7 days);
`aws/spans` (created by X-Ray, retention set to 7 days); log resource policy
`study-planner-transaction-search`; X-Ray destination `CloudWatchLogs`; indexing rule `Default`
(1%); budget `study-planner-monthly` ($5).

## Acceptance criteria evidence

- **AC-01:** as above; `make cloud-down` defined (destroys the baseline, keeps the state bucket),
  not run, so the owner can explore.
- **AC-02:** `make infra-check` passes; policy tests prove `aws_nat_gateway`,
  `aws_opensearchserverless_collection` and `aws_kms_key` are rejected and unknown types fail closed;
  the policy ran on the real plan.
- **AC-03:** `./scripts/verify-least-privilege.sh` under the assumed role:
  approved table reachable; Claude Sonnet 4.6 denied (`not authorized to perform:
  bedrock:InvokeModel`); another table denied (`dynamodb:DescribeTable`); listing tables denied.
  Positive path: `run-slice-03a.sh --cloud` created plan `109b170f-...` with Bedrock Haiku 4.5
  (2,709 ms, 1,217 input / 392 output tokens, `source=agent`) and the item is in the AWS table.
- **AC-04:** unit tests for `local`, `aws` and invalid `DATA_BACKEND`; the cloud run used the AWS
  table through the assumed role's credentials.
- **AC-05:** trace `1207915e895961976586bc5b8bfc0675`: 14 observations in Langfuse and 14 span
  records in CloudWatch `aws/spans` (API, planner, explain, Strands agent, `chat` with prompt,
  output and tokens, `execute_tool PlanExplanation`, validation, `DynamoDB.TransactWriteItems`).
  Correlation ID and request/response bodies on the root span. `X-Trace-Id` header added for lookups.
- **AC-06:** unit and contract tests with the production sanitizer for content off and secrets.
  Scan of the real 28 KB of stored spans: 0 matches for AWS keys, session or secret keys,
  authorization headers, `X-Amz-Security-Token`, Langfuse keys or bearer tokens.
- **AC-07:** contract test with an unreachable collector (< 1 s, 201); real run with the collector
  stopped: 201 in 2.86 s.
- **AC-08:** Bedrock calls this slice: 2 Haiku 4.5 plans, about 1,217 input / 392 output tokens
  each, about $0.006 total at list price. Span volume: about 28 KB per trace (fractions of a cent).
  Cost Explorer was not queried (its API charges per request and data lags up to 24 h); check
  Billing > Cost Explorer filtered by tag `project=study-planner`. Idle cost: S3 state and
  DynamoDB storage plus 7-day logs, cents per month, under the $1 ceiling.

## Defects found and resolved

1. **`aws/spans` is reserved.** Names starting with `aws/` cannot be created by customers; X-Ray
   creates the group when Transaction Search is enabled, with 30-day retention. Removed it from
   Terraform; the log resource policy uses its ARN; `scripts/set-span-retention.sh` (run by
   `make cloud-apply`) sets 7 days.
2. **Tool-call content leaked with content capture off.** Strands records structured output in
   `gen_ai.tool.call.arguments` / `.result`; the filter now removes them.
3. **Traces lost on shutdown.** The batch exporter waits 5 s; the API now flushes on shutdown, and
   Playwright stops it with SIGTERM.
4. **Tests not hermetic.** An exported `OTEL_EXPORTER_OTLP_ENDPOINT` made the app install a real
   provider before the test one. `conftest.py` now clears tracing and provider settings first.
5. **Model output missing in Langfuse.** Strands records content as span events by default;
   `OTEL_SEMCONV_STABILITY_OPT_IN=gen_ai_latest_experimental,gen_ai_span_attributes_only` records
   it as attributes, which Langfuse and CloudWatch display.
6. **Unsafe local-mode credentials.** Local mode previously took `AWS_ACCESS_KEY_ID` from the
   environment and would have sent real keys to DynamoDB Local; it now always uses dummy keys.

7. **The API's own log lines were invisible** (present since Slice 2). `plan_created` is logged at
   INFO, but nothing configured Python logging, so only warnings printed. TDD red:
   `ModuleNotFoundError: study_planner_api.logging_config`. Fix: `configure_logging` at startup
   writes the `study_planner_api` logger to stderr at `LOG_LEVEL` (default INFO; invalid values stop
   startup), without duplicating uvicorn's lines. Verified on a live server: `plan_created` and
   `explainer_fallback` lines with correlation IDs, and no goal text. Backend: 95 tests,
   583/583 statements and 108/108 branches (100%). Shipping logs to CloudWatch Logs is not done.

## Owner-requested change during validation

**Changing the subject resets the study plan.** The plan panel kept showing the previous subject's
plan after the learner picked another subject. TDD red: 3 new page tests failed. Fix: a subject
change clears the displayed plan, any error and the saved `activePlanId`; the subject select is
disabled while a plan is being created, so a late response cannot show the old subject's plan.
Frontend: 22 tests at 100%.

## Owner validation

Validated by the owner on 2026-11-16.

## Things learned that corrected the learning brief

- A Converse call is authorized as `bedrock:InvokeModel`.
- With 1% indexing, `aws xray batch-get-traces` returned nothing; spans are searched in
  CloudWatch Transaction Search / `aws/spans`.
- Langfuse v4 is "events only": the old trace API is retired; `/api/public/v2/observations` works.
- MinIO no longer publishes community images; Langfuse's compose uses a Chainguard image, pinned
  here by digest.

## Known limitations

- Botocore's Bedrock instrumentation adds a second model span (`chat us.anthropic...`) next to the
  Strands `chat` span.
- Assumed-role credentials last 1 hour; restart `run-slice-03a.sh --cloud` after that.
- Langfuse is heavy (six containers).
- The empty draw.io block in the Slice 2 debrief is an unrelated, uncommitted editor change.
