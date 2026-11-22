# Slice 5b test plan

Work is test-first: each behaviour starts with a failing test, then the minimum change, with the
whole suite kept green. The gate is 100% statement, branch, function and line coverage for
backend and frontend.

## Step 0: spike (manual, real AWS and GitHub)

**Question:** does the Gateway's OpenAPI target, with API-key outbound auth, make a GitHub
request that GitHub accepts?
- **Headers:** GitHub rejects requests with no `User-Agent`, and expects
  `Accept: application/vnd.github+json`.
- **Token:** is the token sent as `Authorization: Bearer <token>`?
- **Result shape:** what does the MCP result look like for `201`, and for errors?

**Steps:**
1. Apply the provider and the target only.
2. Call `tools/list` and `tools/call create_study_log_issue` with `backend/scripts/gateway_probe.py`.
3. Call `find_study_log_issues` the same way.

**Record the outcome in `implementation-evidence.md`.**
- If GitHub rejects the request, add the headers as constant header parameters in the OpenAPI
  document, or reconsider the design with the owner.
- The recorded MCP results become the fixtures for the contract tests.

## Test layers

| Layer | What it proves | AC |
| --- | --- | --- |
| **Infra** (`tests/infra`) | Terraform has: the provider using only `api_key_wo`; a target with fixed paths, the `study-log` enum and API-key auth (`Authorization`, `Bearer`); a gateway role limited to this provider and its secret. The OpenAPI operations match `ALLOWED_TOOLS`. The policy rejects a stored `api_key` | AC-01, AC-07 |
| **Policy unit** (`study_planner_infra.allowlist`) | The provider resource is allowed; `api_key` set means failure | AC-01 |
| **Unit: draft checks** | Lengths, `@mentions`, HTML, link rules, learner ID, the note; the marker is appended; the hash is stable | AC-03 |
| **Unit: drafter** | Scripted model: valid draft, schema failure, timeout and model error each give a template with its reason; one turn; no tools | AC-03 |
| **Unit: tool gateway** | Four tools are discovered; a missing app-only tool fails closed for sends only; app-only tools are refused to agents; the tool lists of all agents contain no app-only tool | AC-02 |
| **Unit: sender state machine** | Every transition in the brief's state diagram; the GitHub status-to-reason table; retryable or not; reconciliation found or not found | AC-04, AC-05 |
| **Integration** (DynamoDB Local) | Conditional transactions: two concurrent approvals give one send; events are append-only and written with the state; history order; the 3 sent logs a day limit; the 1 pending draft limit; expiry | AC-04 to AC-06 |
| **Integration** (fake GitHub through the MCP port) | "Created, then timed out", then a retry finds the marker and creates nothing; the canary token appears in no response, log or span | AC-05, AC-07 |
| **Contract** (FastAPI) | Every status code in AC-03 and AC-04: `400`, `404`, `409`, `410`, `422`, `429`, `502`, `503`. The issue is built from stored text only. Spans and attributes are present; logs hold no content | AC-03, AC-04, AC-06, AC-08 |
| **Frontend** (Vitest) | Preview; template label; approve and discard; buttons disabled while a request runs; links only to `https://github.com`; Try again only when allowed; history | AC-09 |
| **Browser** (Playwright, real API and DynamoDB Local, fake GitHub) | Draft → approve → link; draft → discard | AC-09, AC-10 |
| **Cloud, opt-in** | One real issue in the sandbox repository; least privilege: the app and admin roles are denied `GetResourceApiKey` and `GetSecretValue`; state holds no token | AC-01, AC-07 |

## Failure cases that must have a test

- A hash mismatch.
- An expired draft.
- Approving a rejected log.
- Retrying a `sent` log, and a non-retryable `failed` one.
- GitHub `401`, `403`, `404`, `422` and `429`.
- A timeout before the issue is created, and a timeout after it is created.
- The Gateway is unreachable.
- The GitHub tools are missing from `tools/list`.
- Another learner's plan.
- An unknown `log_id`.
- A note over 280 characters, and a note with `@` or HTML.
- The model drafting a link, a mention or the learner ID.

## Quality gates (`./scripts/verify-slice-05b.sh`)

Runs `verify-slice-05a.sh`, which includes every earlier gate, plus the new tests:
- `terraform fmt`, `terraform validate`, checkov, the policy check and infracost (≤ $1 idle);
- ruff, mypy in strict mode, and pytest at 100%;
- ESLint, `tsc`, Vitest at 100%, `npm audit` and `next build`;
- Playwright;
- the Langfuse trace check.
