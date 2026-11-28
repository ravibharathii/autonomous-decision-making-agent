# Slice 5b implementation evidence

## Step 0: spike, GitHub through the Gateway's OpenAPI target (2026-11-22)

**Sandbox:** `ravibharathii/study-log-sandbox`, a private repository with issues enabled.

**Token:** a fine-grained personal access token for that repository only, with Issues read and
write, expiring 2026-12-22. It is kept in the git-ignored `.env.github`, with mode `600`.

### What was applied

Three resources, all created in 6.5 s:
- `aws_bedrockagentcore_api_key_credential_provider.github` (`github-study-log`):
  - the key is set through `api_key_wo` from an ephemeral variable;
  - the Makefile reads `.env.github` into `TF_VAR_github_token` for plan, apply and destroy.
- `aws_bedrockagentcore_gateway_target.github` (`github-study-log`):
  - an inline OpenAPI 3.0.3 document;
  - server `https://api.github.com`;
  - the path fixed to `/repos/ravibharathii/study-log-sandbox/issues`;
  - API-key outbound auth: `HEADER`, `Authorization`, prefix `Bearer`.
- `aws_iam_role_policy.gateway_github`, on the gateway role.

The pay-per-use policy gained `aws_bedrockagentcore_api_key_credential_provider`. A plan that
sets the stored `api_key` attribute is rejected. This was test-first: 2 new tests, which failed,
then passed; 24 of 24 in `test_allowlist.py`.

### The token is kept out of Terraform

| Check | Result |
| --- | --- |
| `grep github_pat_` in `plan.json` and `baseline.tfplan` | no match |
| `api_key_wo` in the plan JSON | `null` |
| `terraform state pull`, searched for `github_pat_` | 0 occurrences |
| Secret created by AgentCore Identity | `bedrock-agentcore-identity!default/apikey/github-study-log-…` in our account |

### Results, as the app role, through `tools/list` and `tools/call`

1. **Discovery.** `tools/list` returned `github-study-log___create_study_log_issue` and
   `github-study-log___find_study_log_issues`.
   - The returned schemas keep `type`, `required` and `enum`, but **drop `minLength`,
     `maxLength`, `minItems` and `maxItems`**.
   - The Gateway still enforces them. A 300-character title gave
     `ValidationException … maxLength validation failed: must be at most 80 characters long`,
     and nothing was sent to GitHub.
2. **IAM: the AWS docs example is incomplete.** With the documented policy, every call failed
   with `An internal error occurred` until the gateway's `exception_level` was set to `DEBUG`
   (temporarily; it has been removed since). The detailed errors then named each missing
   permission in turn.

   | Action | Resources actually required |
   | --- | --- |
   | `bedrock-agentcore:GetWorkloadAccessToken` | the gateway's workload identity (`…/workload-identity/study-planner-tools-tab8uxyjew`) **and** `workload-identity-directory/default` |
   | `bedrock-agentcore:GetResourceApiKey` | the provider **and** `token-vault/default` **and** `workload-identity-directory/default` **and** the gateway's workload identity |
   | `secretsmanager:GetSecretValue` | the provider's generated secret only |

   Each item was proven by removing it and seeing the denial; none is a wildcard. The docs
   example lists only the provider for `GetResourceApiKey`, and a `GatewayName-*` wildcard for
   the workload token.
3. **The `User-Agent` risk is closed.** GitHub returns `403` to a request with no `User-Agent`
   (checked directly). Through the Gateway, `create_study_log_issue` returned `201`:
   - **issue #1** was created, with the label `study-log` and the body exactly as sent,
     including the marker line `study-log-id: spike-0001`;
   - so the Gateway sends a `User-Agent` that GitHub accepts, and the OpenAPI document needs no
     header parameters.
4. **Result shape.**
   - `is_error: false`;
   - no `structured_content`;
   - the full GitHub issue as JSON text, including the user object.

   The app must keep only `number` and `html_url`.
5. **Reconciliation lag (risk 2, observed).** `find_study_log_issues`, called right after the
   create, returned `[]`. A few seconds later the same call, with or without arguments,
   returned issue #1.
6. **GitHub's errors reach the app only with DEBUG.** The owner approved the test on
   2026-11-22.
   1. The token was rotated to an invalid value (`api_key_wo_version` 2).
   2. **Default exception level:** `An internal error occurred. Please retry later.` GitHub's
      status is lost.
   3. **`exception_level = "DEBUG"`:** `Client error: API request failed with status: 401 -
      {"message": "Bad credentials", …, "status": "401"}`, for both `find` and `create`.
   4. The real token was restored (`api_key_wo_version` 3, recorded in `terraform.tfvars`),
      DEBUG was removed, and `find` works again.

   The window without a working token was about 3 minutes.

### Owner decisions after the spike (2026-11-22)

- **AC-05, reconciliation lag:** a retry from `unknown` is allowed only 60 s after the send
  started. An earlier retry gets `409` with `retry_after`.
- **The 401 test:** run (results above).
- **Gateway errors:** the gateway keeps `exception_level = "DEBUG"`.
  - The app parses `status: NNN` from the tool error and maps it to the AC-04 reasons. Anything
    it cannot parse becomes `unknown`.
  - The detailed error text reaches only the app role, the gateway's only caller. It never
    reaches the browser or the logs.
  - In the build, this is set in `tools.tf`, with an infra test written first.

### Spike cost

- Gateway calls and Identity: fractions of a cent.
- Secrets Manager: $0.40 per month from today.
- GitHub: 1 issue in the sandbox.

## The build (2026-11-22), test-first

### What was built

| Layer | Files |
| --- | --- |
| Infra | `infra/baseline/github.tf`; `exception_level = "DEBUG"` in `tools.tf`; GitHub variables and outputs; the Makefile reads `.env.github` into an ephemeral variable for plan, apply and destroy |
| Policy | `study_planner_infra/allowlist.py`: allows the provider resource, and rejects a stored `api_key` |
| Tools port | `tool_gateway.py`: `MODEL_TOOLS` reached through `call()` (agents) and `APP_ONLY_TOOLS` through `call_app_only()` (approval code); `offers()`; list results; `tool_errors.py` reads `status: NNN`; `fake_github.py` |
| Domain | `study_log.py`: draft checks, template, marker, hash, the bounded drafter call, GitHub answer to state |
| State machine | `study_log_service.py`: draft, decide, retry and history, with one conditional transition per change and its events |
| Agent | `strands_drafter.py` (one turn, no tools), `fake_drafter.py`, prompt `study_log_v1.md`, `providers.build_drafter` |
| Storage | `study_log_repository.py`: `LOG#<id>` and `LOG#<id>#EVENT#<nnn>` in the plan partition |
| API | `study_log_api.py`: `POST /plans/{id}/study-logs`, `GET` the same path, `POST …/{log_id}/decision`, `POST …/{log_id}/retry` |
| Traces | GitHub tokens (`github_pat_…`, `gh?_…`) are redacted from every span value |
| UI | `study-log.tsx` (draft, exact preview, approve or discard, Try again, history); `api.ts` client |
| Scripts | `verify-slice-05b.sh`, `cloud-study-log-check.sh`; 6 new checks in `verify-least-privilege.sh`; `run-app.sh --cloud` sets `STUDY_LOG_REPOSITORY` |

No IAM change for the app role: it already had `PutItem`, `UpdateItem`, `ConditionCheckItem` and
`Query` on its table.

### Acceptance criteria and their proof

| AC | Proof |
| --- | --- |
| AC-01 Terraform | `tests/infra/test_github_terraform.py` (7 tests): write-only key, ephemeral variable, fixed paths, one server, `study-log` enum, `Authorization` and `Bearer`, exact gateway-role resources with no `*`, DEBUG errors. 2 policy tests. Applied; the token is absent from plan and state (see spike) |
| AC-02 Allow-list, two classes | `tests/unit/test_app_only_tools.py`: the model door refuses app-only tools; missing GitHub tools fail only sends (`ToolNotOfferedError`); contract test `test_sends_are_refused_when_github_is_not_offered` gives `503` and changes nothing |
| AC-03 Draft | `tests/domain/test_study_log.py` (32 tests), `tests/unit/test_strands_drafter.py` (5 tests), contract tests: preview, unsafe note `422` with no model call, template fallback, pending `409`, daily limit `429` |
| AC-04 Approve or reject | Service tests for each GitHub status and its reason; contract tests: `502` with the log, `409` on a hash mismatch, `410` when expired, reject is final |
| AC-05 At most one issue | Service tests: repeat approval, lost race, timeout before and after the write, a find failure creates nothing, a stuck `sending` log, the 60 s wait. Integration test `test_two_concurrent_approvals_have_exactly_one_winner` against DynamoDB Local. Contract: `409` with `Retry-After: 60` |
| AC-06 Audit trail | Integration tests: events append-only, written with the state, newest first, plan reads unchanged. Contract test for history |
| AC-07 Token never exposed | Least privilege 31/31 (below); canary-token contract test (response, logs, spans); telemetry redaction test; infra test: the app role has no token permissions |
| AC-08 Traces, not logs | `study_log.draft`, `drafter.call`, `study_log.check`, `study_log.decision`, `study_log.retry`, `study_log.result`, `gateway.call` with `gateway.http_status`. A test proves logs hold no title, body or note |
| AC-09 UI | `tests/study-log.test.tsx` (15 tests), the page test (hidden on read-only versions), `e2e/study-log.spec.ts` (2 journeys) |
| AC-10 Modes | `tests/unit/test_fake_github.py` (13 tests); `verify-slice-05b.sh`; `cloud-study-log-check.sh` |

### Commands and results

| Command | Result |
| --- | --- |
| `./scripts/verify-slice-05b.sh` | exit 0. Checkov 93 passed and 0 failed; ruff and strict mypy clean; **552 backend tests, 100.00%** coverage; 0 npm vulnerabilities; **121 frontend tests, 100%** on all four measures; production build; **16 Chromium tests**; Langfuse trace check |
| `./scripts/verify-least-privilege.sh` | exit 0, **31/31** (25 before). New checks: app and admin denied `secretsmanager:GetSecretValue` on the token's secret and `GetWorkloadAccessToken`; app and admin `GetResourceApiKey` refused |
| `./scripts/cloud-study-log-check.sh` | Haiku plan (agent); Haiku draft, source `agent`, **1 model turn, 1,330 input and 247 output tokens, 1.6 s**; approve gave `200` in 2 s with **issue #2**; approving again gave `200` with the same issue; events `drafted -> approved -> sending -> sent`; no token in the API log |

### Defects found and fixed

1. **The template dropped the learner's goal.** An empty learner ID matched every text in the
   "contains the learner ID" check. The check now runs only with a real ID.
2. **The fake GitHub's errors had no `status`.** Parsing happened only in the MCP client, so
   failures read as `unknown`. Moved `tool_error` to `tool_errors.py`, shared by both.
3. **The least-privilege probe for `GetResourceApiKey` proves less than its name said.** AWS
   refuses it with `AccessDeniedException: Invalid workload access token` before checking IAM.
   - The real IAM barrier is one step earlier: the app role is denied
     `GetWorkloadAccessToken`, so it can never get a token to ask the vault with. It is also
     denied the secret itself.
   - The probe is relabelled "refused: no workload token", and an admin
     `GetWorkloadAccessToken` check was added.
   - AC-07's wording ("`GetResourceApiKey` denied") is met in effect, not literally.
4. **Test-only issues:**
   - MCP's test server hides plain exception text, so the test raises `ToolError` instead;
   - a reused `Response` body in a Vitest test;
   - Next.js's own empty `role="alert"` route announcer made a Playwright selector ambiguous,
     so it is now scoped to the panel.

### Deviations and additions (for the owner)

- **A stuck send can be recovered.** If the API stops between `sending` and the result, the log
  would stay in `sending`. Try again is allowed from `sending` after the same 60 s and
  reconciles first. This is not in the AC; it uses the same safety rule as `unknown`.
- **The limits are checked by reading, not atomically.** "1 draft awaiting approval" and "3 sent
  per day" are read then written, so two simultaneous drafts could both pass. They are limits,
  not safety rules; the one-issue-per-log guarantee is atomic.
- **Local links are plain text.** In `--fake` and `--local`, the issue link is
  `https://example.invalid/…`. The UI links only `https://github.com/…`, so it shows as text.

### Known limitations

- **The token expires 2026-12-22.** After that every post fails with `credential_invalid`.
  To rotate: write the new token to `.env.github`, set `github_token_version = 4` in
  `terraform.tfvars`, then run `make cloud-plan cloud-apply`.
- **DEBUG errors.** The gateway's DEBUG exception level gives detailed errors to its only caller,
  the app role. The app keeps the status and drops the text.
- **The issue list lags.** The 60 s wait makes a duplicate after a timeout unlikely, not
  impossible.
- **Erasing memory leaves study logs.** `DELETE /learner/memory` does not delete study logs
  (AgentCore Memory only), and deleting issues on GitHub is up to the owner.
- **Idle cost.** About $0.40 per month for the Identity-created secret.
