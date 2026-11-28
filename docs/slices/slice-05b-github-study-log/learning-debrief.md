# Slice 5b learning debrief: one external write with human approval

`brief.md` shows where the data lives and moves, the log's states, and who may do what. This
section walks through each call step by step, as measured in the cloud run on 2026-11-22.

## 1. What was built

### 1.1 `POST /plans/{id}/study-logs`: draft

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant SVC as Study log service
    participant DR as Drafter agent (no tools)
    participant H as Haiku
    participant DB as DynamoDB

    L->>API: POST /plans/{id}/study-logs {note?}
    alt Not the owner, or unknown plan
        API-->>L: 404
    else Note has @, HTML, a link or the learner ID
        API-->>L: 422, no model call
    end
    API->>SVC: draft(plan, note)
    SVC->>DB: Query LOG# items
    alt A draft is awaiting approval
        SVC-->>L: 409 with that draft
    else 3 logs already sent today
        SVC-->>L: 429
    end
    SVC->>DR: goal, topics done and next, note, allowed links
    DR->>H: 1 turn: system prompt study_log_v1, structured output StudyLogText
    H-->>DR: title, body (1,330 in, 247 out, 1.6 s)
    DR-->>SVC: draft
    alt Every check passes
        SVC->>SVC: append study-log-id marker, SHA-256 of title and body
    else Unsafe text, schema, turn limit, model error or timeout
        SVC->>SVC: template, with the fallback reason
    end
    SVC->>DB: TransactWriteItems: owner check, LOG item, first EVENT item (drafted)
    API-->>L: 201 repository, title, exact body, content_sha256, expires_at
```

### 1.2 `POST …/{log_id}/decision`: approve or reject

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant SVC as Study log service
    participant DB as DynamoDB
    participant GC as Tool gateway client
    participant GW as AgentCore Gateway
    participant ID as Identity token vault
    participant GH as api.github.com

    L->>API: decision {approve, content_sha256}
    API->>SVC: decide
    SVC->>DB: Get the log and its events
    alt Already sent (or sending, failed, unknown)
        SVC-->>L: 200 or 502 with the current state, nothing sent
    else Rejected or expired before
        SVC-->>L: 409
    else Hash differs
        SVC-->>L: 409
    else Past expires_at
        SVC->>DB: awaiting_approval to expired, event expired
        SVC-->>L: 410
    else reject
        SVC->>DB: awaiting_approval to rejected, event rejected (actor: the learner)
        SVC-->>L: 200 rejected
    end
    SVC->>GC: offers(create_study_log_issue)?
    alt Not offered, or Gateway unreachable
        SVC-->>L: 503, nothing changed
    end
    SVC->>DB: Conditional: status IN (awaiting_approval) to sending, events approved and sending
    alt Condition failed: another request won
        SVC-->>L: 200 with the winner's state
    end
    SVC->>GC: call_app_only(create_study_log_issue, stored title and body, labels [study-log])
    GC->>GW: tools/call, SigV4 with the app role
    GW->>ID: GetWorkloadAccessToken, GetResourceApiKey, with the gateway role
    ID-->>GW: token, from the generated Secrets Manager secret
    GW->>GH: POST /repos/ravibharathii/study-log-sandbox/issues, Authorization Bearer
    alt 201
        GH-->>GW: the issue
        SVC->>DB: sending to sent, issue number 2 and its URL, event sent
        API-->>L: 200 sent with the link (2 s in total)
    else 401, 403, 404, 422 or 429 (DEBUG error carries "status: NNN")
        SVC->>DB: sending to failed, with the reason and whether it is retryable
        API-->>L: 502 with the log, never GitHub's error text
    else Timeout, Gateway down or no status
        SVC->>DB: sending to unknown
        API-->>L: 502 unknown: try again to check
    end
```

### 1.3 `POST …/{log_id}/retry`: Try again

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant SVC as Study log service
    participant DB as DynamoDB
    participant GW as Gateway to GitHub

    L->>SVC: retry
    alt sent
        SVC-->>L: 200 the same issue
    else rejected, expired, or failed and not retryable
        SVC-->>L: 409
    else unknown or stuck in sending, less than 60 s after the send started
        SVC-->>L: 409 retry_after, Retry-After header
    end
    SVC->>DB: Conditional: current status to sending, event sending (retry)
    alt Was unknown or sending
        SVC->>GW: find_study_log_issues (label study-log, state all, newest 30)
        alt Find failed
            SVC->>DB: unknown, reconcile_failed. Nothing is created
        else Marker study-log-id found
            SVC->>DB: sent with that issue, event reconciled
            SVC-->>L: 200 sent, no second issue
        end
    end
    SVC->>GW: create_study_log_issue
    Note over SVC,GW: then the same results as 1.2
```

### 1.4 `GET /plans/{id}/study-logs`: history

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant DB as DynamoDB

    L->>API: GET /plans/{id}/study-logs
    alt Not the owner
        API-->>L: 404
    end
    API->>DB: Query PK = PLAN#id, SK begins_with LOG#, consistent read
    DB-->>API: LOG items and their EVENT items
    API-->>L: 200 newest first. A draft past its expiry is shown as expired
```

## 2. Features and how they behaved

- **AgentCore Identity, API-key credential provider.**
  - **Storing the token:** one `aws_bedrockagentcore_api_key_credential_provider`, with the
    token passed through the **write-only** `api_key_wo`. Identity created a Secrets Manager
    secret in our account (`bedrock-agentcore-identity!default/apikey/github-study-log-…`).
  - **Keeping it out of Terraform:** the token was in neither the plan file nor the state.
  - **Rotating it:** bump `api_key_wo_version`. We did, twice, during the spike's `401` test.
- **Gateway outbound auth on an OpenAPI target.**
  - **Why OpenAPI:** Lambda targets cannot carry an API key, so GitHub is an OpenAPI target
    with fixed paths.
  - **The token:** the Gateway added `Authorization: Bearer <token>` itself.
  - **The `User-Agent` risk:** none in practice. The Gateway sends one, and GitHub accepted it.
- **The IAM you actually need.** The docs' example was incomplete: it ran only after 4 extra
  resources, each found from a denial. The gateway role needs:
  - **`GetWorkloadAccessToken`** on its own workload identity and the default directory;
  - **`GetResourceApiKey`** on the provider, `token-vault/default`, the directory and its
    workload identity;
  - **`GetSecretValue`** on the generated secret.
- **Errors through the Gateway are hidden by default.** At the default exception level, a
  GitHub `401` reached the app only as "An internal error occurred".
  - **The fix:** with `DEBUG` it carries `status: 401`. We chose DEBUG, so the app reads the
    status and never passes the text on.
- **Two doors on the tools port.**
  - **`call()`:** the model tools, which agents use.
  - **`call_app_only()`:** the GitHub tools, which only the approval code uses.
  - **The result:** an agent cannot reach a write even by mistake, and the drafter has no
    tools at all.
- **Propose, approve, execute.**
  - **The model writes text only.** Code checked it (Haiku's draft passed in the cloud run).
  - **The learner approved a SHA-256-bound draft.** Code sent the stored text, once.

## 3. Walkthrough

1. **AgentCore console → Identity → Outbound auth:** `github-study-log`, type API key. You see
   its secret ARN, not the value.
2. **AgentCore console → Gateways → `study-planner-tools`:** two targets now: the Lambda
   (`study-planner-tools`) and the OpenAPI target `github-study-log` with outbound auth *API
   key*.
3. **IAM → `study-planner-gateway` → `study-planner-gateway-github`:** the 3 statements and
   their exact resources.
4. **Langfuse, trace `f236344f39da180456ce24ab08c0d633`:** `POST /plans/{plan_id}/study-logs` →
   `study_log.draft` → `drafter.call` → `invoke_agent` → one `chat` generation (1,330 / 247
   tokens) → `study_log.check` → `DynamoDB.TransactWriteItems`.
5. **DynamoDB → `study-planner` → partition `PLAN#a2323823-…`:** `LOG#…` and its four
   `…#EVENT#00n` items.
6. **GitHub → `ravibharathii/study-log-sandbox` → Issues:** #1 (spike) and #2 (cloud check),
   each labelled `study-log`, with the marker line at the bottom.

## 4. Measured

| Item | Result |
| --- | --- |
| Terraform | the spike: 3 added in 6.5 s; then 7 policy and gateway updates of 1 change each |
| Least privilege | 31/31 (25 before) |
| Draft (Haiku) | 1 model turn, 1,330 input and 247 output tokens, 1.6 s, about **$0.0026** |
| Approve to issue | 2 s end to end (Gateway, Identity, GitHub) |
| Plan in the cloud check | 19,705 input and 1,516 output tokens, 11 s, about $0.027 |
| Slice Bedrock spend | the cloud check: about $0.03 (plan + draft). The spike used no model |
| Idle cost added | about $0.40 per month (the Identity secret); Gateway tool indexing for 4 tools, about $0.0008 per month |
| Offline gates | 552 backend and 121 frontend tests at 100%, 16 browser tests |

## 5. What changes in production

- **A GitHub App with per-user consent (3-legged OAuth)** through an Identity OAuth2 credential
  provider. Each learner posts as themselves to their own repository, and tokens are
  short-lived and refreshed by the vault. It needs sign-in (Slice 8).
- **AgentCore Policy (Cedar) on the Gateway** as a second gate for writes, for example "create
  only with label `study-log`, only for this principal".
- **No DEBUG errors.** Map target errors in a Gateway interceptor, or call GitHub from a Lambda
  that returns structured statuses, so detailed errors are not needed.
- **Atomic limits.** A counter item updated in the same transaction would make the per-day and
  pending limits exact.
- **An outbox.** Write "send requested" first, and let a worker post and reconcile, so a crash
  never leaves `sending` waiting for a learner's retry.
- **Token rotation automation** and an alert before expiry.

## 6. Check your understanding

1. Why is GitHub an OpenAPI target and not another tool in the Lambda?
2. Which role reads the token, and why can the app role not do it even with a forged request?
3. What exactly does `content_sha256` protect against?
4. A send times out. Walk through what happens on Try again at 30 s, and at 90 s.
5. Why did we need the gateway's DEBUG exception level, and what does the app do with the text?

## 7. Hands-on exercise

Rotate the token yourself:
1. Create a new fine-grained token.
2. Replace the value in `.env.github`.
3. Set `github_token_version = 4` in `infra/baseline/terraform.tfvars`.
4. Run `make cloud-plan`. The plan shows only `api_key_wo_version: 3 → 4`, never a token. Then
   run `make cloud-apply`.
5. Run `./scripts/cloud-study-log-check.sh` and find the new issue.
6. Revoke the old token on GitHub.

## 8. What the next slices build on

- **5c, goal-shaped plans:** each plan stores its own topics, and the agent picks the curated
  topic that best matches the goal.
- **5d, any subject:** generated curricula, validated by code.
- **Slice 6, evaluation, alerts and cost attribution:** the study log's `study_log.result` spans
  and the draft's fallback reasons are ready-made inputs.
