# Slice 3a test-first plan

Every behavior starts with a failing test whose red run is recorded in the evidence.

## Backend unit and contract tests (100% coverage)

- Telemetry setup: content on and off; OTLP endpoint configuration; disabled when no endpoint.
- Spans captured with an in-memory exporter: one trace per `POST /plans`, the expected span names,
  parent-child links, the correlation ID on the root, request and response bodies when content is
  on, none when off.
- Planner and validation spans carry `source` and `fallback_reason`.
- Redaction: authorization headers, AWS key patterns, session tokens and Langfuse keys never appear
  in any exported span attribute or event.
- Exporter failure (unreachable endpoint) does not affect the response.
- `DATA_BACKEND`: `local` and `aws` build the right repository; an unknown value raises at startup;
  `aws` uses the default credential chain, never dummy keys.

## Policy tests (Python, 100% coverage)

- Fixture plans: approved resources pass; each banned type fails with a clear message; unknown
  types fail closed.

## Infrastructure checks

- `terraform fmt -check`, `terraform validate` for bootstrap and baseline.
- `checkov` on both configurations.
- Allow-list policy on the real `terraform plan` JSON.

## Real AWS verification (opt-in, owner-approved, cost recorded)

- `make cloud-up` twice: the second plan shows no changes.
- Assumed role: creates a plan through Bedrock and DynamoDB; is denied a non-approved model and
  another table.
- A real plan produces a trace visible in Langfuse and in CloudWatch / X-Ray, found by correlation
  ID.
- `make cloud-down` then `make cloud-up` again.

## Browser acceptance

- Default (fake provider, DynamoDB Local, collector running): existing journeys still pass; spans
  reach Langfuse.
- Opt-in cloud: the real-model browser test passes with `DATA_BACKEND=aws` and the assumed role.

## Quality gates

- 100% statement, branch, function and line coverage for handwritten Python and TypeScript.
- Ruff, strict mypy, ESLint, tsc, npm audit, production build.
- `./scripts/verify-slice-03a.sh` runs every default gate plus `make infra-check`, with no AWS calls
  or cost.
