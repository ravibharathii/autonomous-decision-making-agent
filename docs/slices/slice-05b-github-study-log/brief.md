# Slice 5b brief: a GitHub study log, posted only after approval

- **Status:** validated by the owner on 2026-11-22, in the browser, in both fake and cloud mode.
- **Documents:**
  - `learning-brief.md` (approved 2026-11-22);
  - `acceptance-criteria.md` (approved 2026-11-22, defaults accepted);
  - `test-plan.md`;
  - `implementation-evidence.md` (spike and build);
  - `learning-debrief.md`, with a sequence diagram for each endpoint.

## Problem and user

- **User:** a learner with a plan who wants a public record of their progress outside the app,
  without the agent ever acting on their behalf unasked.
- **Outcome:** one GitHub issue per approved study log, in the owner's sandbox repository,
  with exactly the approved text. It is never duplicated and is always traceable.

## Journey

- **Starts** when the learner presses **Draft study log** on a plan.
- **Ends** when the learner sees the posted issue's link, or a clear failed or unknown state
  with a safe **Try again**.

## Scope

**In scope:**
- **Drafting:** a drafter agent (one turn, no tools) with checks in code and a template
  fallback.
- **Approval:** approval tied to the content hash, plus reject and expiry.
- **Sending:**
  - a state machine with conditional writes;
  - reconciliation by an embedded marker;
  - an append-only audit trail.
- **In AWS:**
  - an AgentCore Identity API-key credential provider;
  - a Gateway OpenAPI target for two GitHub operations, with the repository fixed in its paths;
  - the allow-list grows by an app-only class of tools.
- **UI:** draft, preview, approve or discard, try again, and a study log history.
- **Modes:** an in-process fake GitHub for `--fake` and `--local`, and an opt-in real-GitHub
  test.

**Out of scope:**
- editing drafts;
- OAuth and GitHub Apps;
- AgentCore Policy (Cedar);
- Gateway interceptors;
- closing or editing issues;
- per-learner repositories;
- any write chosen by the model.

## Where the data lives and moves

```mermaid
flowchart LR
    subgraph Browser
        UI["Plan page: Draft study log, preview, Approve and post, history"]
    end

    subgraph API["FastAPI on your machine"]
        EP["Study log endpoints"]
        DRAFTER["Drafter agent: no tools"]
        CHECK["Draft checks: plain code"]
        SENDER["Sender: state machine"]
        GC["Tool gateway client: app-only tools"]
    end

    subgraph AWS
        HAIKU["Bedrock: Claude Haiku 4.5"]
        DDB[("DynamoDB: LOG#id and LOG#id#EVENT#n in the plan partition")]
        GW["AgentCore Gateway study-planner-tools"]
        T2["Target github-study-log: OpenAPI, API-key outbound auth"]
        VAULT["Identity token vault: provider github-study-log"]
        SM[("Secrets Manager: the token")]
    end

    GH["api.github.com: /repos/owner/repo/issues only"]

    UI -->|"1. draft"| EP
    EP -->|"2. progress, goal, note"| DRAFTER
    DRAFTER <-->|"3. one turn"| HAIKU
    DRAFTER -->|"4. title, body"| CHECK
    CHECK -->|"5. awaiting_approval and content hash"| DDB
    EP -->|"6. exact preview"| UI
    UI -->|"7. approve with hash"| EP
    EP --> SENDER
    SENDER -->|"8. conditional: to sending"| DDB
    SENDER -->|"9. create_study_log_issue"| GC
    GC -->|"10. tools/call, SigV4"| GW
    GW --> T2
    T2 -->|"11. read key, gateway role"| VAULT
    VAULT --- SM
    T2 -->|"12. POST, Bearer token"| GH
    SENDER -->|"13. sent, failed or unknown, plus event"| DDB
    EP -->|"14. issue link"| UI
```

| Learner action | API call | What it does |
| --- | --- | --- |
| Draft study log | `POST /plans/{id}/study-logs` | Draft, check, store `awaiting_approval`, return the preview and `content_sha256` |
| Approve and post | `POST /plans/{id}/study-logs/{log_id}/decision` `{decision: approve, content_sha256}` | Send once; `sent` with the link, or `failed` or `unknown` |
| Discard | Same endpoint, `reject` | `rejected`, never sendable |
| Try again | `POST /plans/{id}/study-logs/{log_id}/retry` | From `failed` (retryable) or `unknown`; reconcile first |
| Study log history | `GET /plans/{id}/study-logs` | Logs newest first, each with status, link and events |

## The log's states

```mermaid
stateDiagram-v2
    [*] --> awaiting_approval: drafted
    awaiting_approval --> rejected: reject
    awaiting_approval --> expired: after 24 h
    awaiting_approval --> sending: approve with matching hash
    sending --> sent: GitHub 201
    sending --> failed: GitHub 4xx
    sending --> unknown: timeout or Gateway down
    failed --> sending: retry, if retryable
    unknown --> sent: retry finds the marker
    unknown --> sending: retry, marker not found
    sent --> [*]
    rejected --> [*]
    expired --> [*]
```

## Who may do what after 5b

| Role | May | May not |
| --- | --- | --- |
| `study-planner-app` | `InvokeGateway`, as in 5a | `GetWorkloadAccessToken`, so no `GetResourceApiKey`; read the token's secret |
| `study-planner-gateway` | invoke the tool Lambda; `GetWorkloadAccessToken` on its own workload identity; `GetResourceApiKey` on `github-study-log` (plus the vault, directory and its identity, found in the spike); `GetSecretValue` on its secret | other providers or secrets |
| `study-planner-tools` (Lambda) | unchanged from 5a | anything to do with the token |
| `study-planner-admin` | ingestion, as before | the Gateway or the token |

## Data ownership and persistence

- **Where logs live:** in the plan's partition, `LOG#<ulid>`, with events `LOG#<ulid>#EVENT#<nnn>`.
  - They are owned by the plan's learner.
  - They are kept as long as the plan.
  - They are not erased by `DELETE /learner/memory`, because that endpoint erases AgentCore
    Memory only (documented).
- **What GitHub holds:** the issue holds the title, the body and the marker, and never the
  learner ID. Deleting an issue on GitHub is up to the owner.

## Risks

1. GitHub needs `User-Agent` and `Accept` headers. A spike in the first build step checks what
   the Gateway's OpenAPI target sends, before any other work.
2. An unknown outcome followed by a create could make a duplicate if the issue list lags behind.
   This is mitigated by reconciling against the newest 30 `study-log` issues; the leftover risk
   is documented.
3. The Secrets Manager secret adds about $0.40 per month while idle.
4. The token expires after 30 days. Afterwards every log fails with `credential_invalid` until
   the token is rotated.

## Measured in AWS and GitHub (2026-11-22)

- **Spike:** issue #1 was posted through the Gateway. The token is absent from plan and state.
  The gateway role needed 4 resources more than the AWS docs list.
- **Cloud check (`./scripts/cloud-study-log-check.sh`):**
  - the Haiku draft took 1 turn, 1,330 input and 247 output tokens, 1.6 s, about $0.0026;
  - approval posted issue #2 in 2 s;
  - approving again returned the same issue;
  - events: drafted → approved → sending → sent.
- **Least privilege:** 31/31.
- **Offline gates:** `./scripts/verify-slice-05b.sh` exit 0 (552 backend and 121 frontend tests
  at 100%, 16 Chromium tests).

## How to run

```bash
./scripts/run-app.sh                 # fake GitHub in-process, $0
./scripts/run-app.sh --cloud         # real issues in ravibharathii/study-log-sandbox
./scripts/verify-slice-05b.sh        # offline gates
./scripts/verify-least-privilege.sh  # AWS: the app and admin roles cannot read the token
./scripts/cloud-study-log-check.sh   # AWS and GitHub: one real issue, about $0.03
```
