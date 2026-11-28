# Slice 5b acceptance criteria (approved by the owner on 2026-11-22, defaults accepted)

The numbers marked *(D#)* are the approved defaults in `learning-brief.md` section 11.

## AC-01: Identity provider and GitHub target by Terraform

Terraform creates:
- an `aws_bedrockagentcore_api_key_credential_provider` named `github-study-log`:
  - its key is set only through the write-only `api_key_wo`, from `TF_VAR_github_token`
    *(D6)*;
  - it is rotated by bumping `api_key_wo_version`;
- a second target, `github-study-log`, on the existing gateway:
  - an inline OpenAPI document with server `https://api.github.com` and two operations,
    `create_study_log_issue` and `find_study_log_issues`;
  - the paths are fixed to `/repos/<github_owner>/<github_repo>/issues` from git-ignored
    variables;
  - `labels` is an enum with the single value `study-log`;
  - outbound auth is the API-key provider, sent as the `Authorization` header with the prefix
    `Bearer`;
- changes to the gateway role: `GetResourceApiKey` on this provider, and `GetSecretValue` on
  its secret only.

**Checks:**
- the plan passes `terraform validate`, checkov and the pay-per-use policy;
- the policy allows the provider resource, and fails a plan in which the stored `api_key`
  attribute is set;
- `terraform show` of state contains no token;
- idle cost stays under $1 per month (about $0.40, for the secret).

## AC-02: Allow-list with an app-only class

- **What the app expects:** discovery expects four tools:
  - the two 5a model tools;
  - two app-only tools, each with the expected required inputs:
    - `create_study_log_issue`: `title`, `body`, `labels`;
    - `find_study_log_issues`: no required inputs.
- **What the model gets:** no Strands agent is ever given an app-only tool. A test inspects
  every agent's tool list.
- **If the GitHub tools are missing or changed:**
  - drafting still works;
  - approval and retry return `503` and send nothing;
  - plan creation is unaffected.

## AC-03: Draft a study log

`POST /plans/{plan_id}/study-logs` takes an optional `note` (at most 280 characters).
- **Ownership:** it requires the owner's `X-Learner-Id`; without it the call returns `400`, and
  for an unknown plan or another learner's plan `404`.
- **Limits:**
  - if a draft is already `awaiting_approval` on the plan, it returns `409` with that draft
    *(D4)*;
  - after 3 logs were sent for this plan today (UTC), it returns `429` *(D4)*.
- **The drafter agent** has one turn and no tools (prompt `study_log_v1`) *(D1)*. Its input is
  the latest version's goal, the topics done and the next topics, and the note, labelled as
  untrusted.
- **Checks in code:**
  - title 1 to 80 characters, body at most 2,000;
  - no `@` mention, no HTML tag, no learner ID;
  - no link other than the plan's citation and AWS update links.
- **Fallback:** if a check fails, or on a model error, timeout or schema failure, the draft is a
  template, with `source: template` and the reason recorded.
  - A note that fails the checks gives `422`, with no model call.
- **Stored:**
  - code appends the marker line `study-log-id: <log_id>` to the body;
  - the draft is stored as `awaiting_approval` with `content_sha256` and `expires_at` (24 hours
    later, *D3*), together with the event `drafted`, in one transaction.
- **Returns** `201` with the repository (`owner/repo`), the title, the body exactly as it will be
  sent, `source`, `content_sha256` and `expires_at`.

## AC-04: Approve or reject

`POST /plans/{plan_id}/study-logs/{log_id}/decision` takes `{decision, content_sha256}`, with the
same ownership checks as AC-03. An unknown `log_id` returns `404`.
- **reject:** the log becomes `rejected`, with the event `rejected`, and the call returns `200`.
  A rejected log can never be sent.
- **Stale requests:**
  - a hash that differs from the stored one returns `409`;
  - a draft past `expires_at` returns `410`, and the log becomes `expired`.
- **approve:**
  1. One conditional `TransactWriteItems` moves the log from `awaiting_approval` to `sending`
     and writes the events `approved` and `sending`.
  2. The app calls `create_study_log_issue` with the **stored** title and body and the label
     `study-log`. Nothing from the request body goes into the issue.
- **Results:**

  | GitHub answer | Status | Response |
  | --- | --- | --- |
  | `201` | `sent`, with `issue_number` and `issue_url` | `200` |
  | `401` | `failed`, `credential_invalid`, not retryable | `502`, with the status and reason |
  | `403` or `404` | `failed`, `not_permitted`, not retryable | `502`, with the status and reason |
  | `422` | `failed`, `rejected_by_github`, not retryable | `502`, with the status and reason |
  | `429` | `failed`, `rate_limited`, retryable | `502`, with the status and reason |
  | Timeout or Gateway unreachable | `unknown` | `502`, with the status and reason |

  Each result writes its event.

  How the GitHub status is read (owner decision, 2026-11-22):
  - the gateway runs with `exception_level = "DEBUG"`, so a tool error carries
    `status: NNN`;
  - the app parses that status;
  - an error it cannot parse is treated as `unknown`;
  - the error text is never returned to the browser or written to logs; the browser gets only
    the reason.

## AC-05: At most one issue per log

- **Concurrent requests:** two concurrent approvals of the same draft make exactly one
  `create_study_log_issue` call. The loser gets `200` with the current state.
- **Repeats:** repeating the approval of a `sent` log returns `200` with the same issue and
  calls nothing.
- **Retry:** `POST …/{log_id}/retry` is allowed only from a retryable `failed` or from
  `unknown`; otherwise it returns `409`.
  - From `unknown`, it is allowed only 60 s after the send started, because GitHub's issue
    list lags behind a create (seen in the spike). An earlier retry returns `409` with
    `retry_after` (amended by the owner on 2026-11-22).
  - From `unknown`, it first calls `find_study_log_issues` (newest 30 `study-log` issues) and
    searches for the marker:
    - if the marker is found, the log becomes `sent` with that issue and the event
      `reconciled`, and nothing is created;
    - if it is not found, the log is created as in AC-04.
- **Proof:** an integration test with a fake GitHub injects a timeout after the issue was
  created, and proves that the retry finds it.

## AC-06: Audit trail and history

- **Events:** every state change writes an append-only event in the same transaction. Each
  event records:
  - the time and type;
  - the actor (learner ID, `agent` or `system`);
  - `content_sha256`;
  - the GitHub status and issue number, when there is one.

  Earlier events are never updated.
- **History:** `GET /plans/{plan_id}/study-logs` returns the plan's logs newest first. Each log
  has its status, title, issue link and events.
  - It requires the owner, like the other plan endpoints.

## AC-07: The token is never exposed

- **App role:** `verify-least-privilege.sh` shows `GetResourceApiKey` on the provider and
  `GetSecretValue` on its secret are **denied**.
- **Admin role:** both are denied.
- **Gateway role:** an infra test checks its permissions on the Terraform.
- **Logs and traces:** no response, log line or trace attribute contains the token. A test
  scans captured spans and logs for a canary token used by the fake GitHub.

## AC-08: Visible in traces, private in logs

- **Spans:**
  - `study_log.draft`, with the source and the fallback reason;
  - `study_log.decision`;
  - `gateway.call` for each GitHub tool;
  - `study_log.result`, with the status, GitHub status code and issue number.
- **Content:** the title and body may appear in traces (ADR 0003), never in logs.

## AC-09: UI

- **On a plan:** a **Draft study log** button, with an optional note field (at most 280
  characters).
- **The preview shows:**
  - the target repository;
  - the title and body exactly as they will be posted;
  - a "template" label if the draft is a template;
  - the expiry time;
  - **Approve and post** and **Discard**.
- **After posting:**
  - `sent` shows the issue link (only `https://github.com/...`);
  - `failed` and `unknown` show the reason, and **Try again** only when a retry is allowed.
- **Study log history** lists past logs with their status and events.
- **Pending requests:** the buttons are disabled while a request is in flight.

## AC-10: Tests and modes

- **Coverage:** TDD with 100% backend and frontend coverage.
- **Modes:**
  - `--fake` and `--local`: an in-process fake GitHub *(D8)*, behind the same tool-gateway port.
    It numbers issues and can be told to return each failure in AC-04, including
    "created, then timed out";
  - `--cloud`: the Gateway target and real GitHub.
- **No network in tests:** no test calls AWS or GitHub. An opt-in cloud test posts one real
  issue to the sandbox repository.
- **Offline gates:** `./scripts/verify-slice-05b.sh`.
- **Browser:** a journey covers draft → approve → link, and another covers draft → discard.

## Defaults (approved)

- *(D1)* The agent drafts, with a template fallback.
- *(D2)* No editing of drafts.
- *(D3)* Drafts expire after 24 hours.
- *(D4)* Limits: 1 draft awaiting approval per plan, and 3 sent logs per plan per UTC day.
- *(D5)* The token is a fine-grained personal access token for one private sandbox repository,
  with Issues read and write, valid for 30 days.
- *(D6)* The token reaches AWS through the write-only `api_key_wo`, from `TF_VAR_github_token`.
- *(D7)* AgentCore Policy is left out of 5b.
- *(D8)* `--fake` and `--local` use an in-process fake GitHub.
