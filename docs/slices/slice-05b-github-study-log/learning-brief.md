# Slice 5b learning brief: one external write with human approval

- **Status:** approved by the owner on 2026-11-22, together with the acceptance criteria and
  the defaults D1 to D8 (section 11).
- **Owner decision, 2026-11-22:**
  - 5b adds one external write: a GitHub "study log" issue in a sandbox repo owned by the owner.
  - It uses an AgentCore Identity API-key credential provider, with human approval, idempotency
    and an audit trail.
- **Builds on:**
  - Slice 4a: progress per topic, and the learner ID;
  - Slice 5a: the Gateway, the SigV4 tool client and the allow-list that fails closed.

## 1. What you will be able to do at the end

- **Post a study log to GitHub, but only after approving it.**
  1. On a plan, the learner presses **Draft study log**.
  2. The agent writes a short log: what was done, what is next, and an optional note. Code
     checks the draft.
  3. The learner sees **exactly** what will be sent, and to which repository.
  4. Nothing leaves AWS until the learner presses **Approve and post**. The app then creates
     one GitHub issue and shows its link.
- **Explain why the model never gets the write tool.** The model only proposes text. Plain code
  performs the write, after approval and against a fixed repository.
- **Explain where the GitHub token lives.**
  - It is stored in the **AgentCore Identity token vault**.
  - The **Gateway** fetches it and adds it to the outgoing request.
  - The app, the model, the logs, the traces and Terraform state never see it.
- **Explain idempotency.** Double-clicking, retrying after a timeout, or two browser tabs at once
  still give **at most one issue** per approved log.
- **Read the audit trail.** Every log shows who proposed, approved or rejected it, what was sent,
  and what GitHub answered.

## 2. Features and concepts

### AgentCore Identity: outbound credentials

AgentCore Identity has two halves:
- **Inbound** checks who calls the agent. 5a used IAM for the Gateway; JWT comes with sign-in in
  Slice 8.
- **Outbound** holds credentials the agent uses to call **other** services. This half is new in
  5b.

Outbound credentials live in a **token vault**, behind a **credential provider**. There are two
kinds:

| Kind | For | In 5b |
| --- | --- | --- |
| **API-key credential provider** | A static key or personal access token | **Use**: a GitHub fine-grained personal access token |
| **OAuth2 credential provider** | Tokens obtained by an OAuth flow, either for the app itself (2-legged) or on behalf of a user who consents (3-legged) | Explain only. A GitHub App with user consent is the production path |

Facts checked on the AWS docs, 2026-11-22:
- **Where the key is kept.** When you create an API-key provider, AgentCore Identity stores the
  key in an **AWS Secrets Manager secret** that it generates. You can also point it at a secret
  you already have.
- **How the key is read.** Readers need `bedrock-agentcore:GetResourceApiKey` on the provider
  (`token-vault/<id>/apikeycredentialprovider/<name>`) and `secretsmanager:GetSecretValue` on
  that secret.
- **Cost.** Identity is **free when used through Gateway or Runtime**. Used directly, it costs
  $0.010 per 1,000 keys requested.

### Gateway outbound auth: which targets can use an API key

A Gateway target can attach a credential to each outgoing call. API keys work only on some
target types:

| Target type | API-key outbound auth |
| --- | --- |
| Lambda (used in 5a) | **No** |
| Smithy model | No |
| OpenAPI schema | **Yes** |
| MCP server, API Gateway stage | Yes |

This drives the design. The GitHub tool is an **OpenAPI target**, not a Lambda:
1. We give the Gateway a small OpenAPI document. It describes two GitHub REST operations and
   names `https://api.github.com` as the server.
2. The Gateway turns each operation into an MCP tool.
3. On every call, the Gateway reads the token from the vault and sends it as
   `Authorization: Bearer <token>`. The credential location, parameter name and prefix are all
   configurable.

There is no Lambda and no custom code between the Gateway and GitHub. The repository is written
into the OpenAPI **paths** (`/repos/<owner>/<repo>/issues`), so no caller can choose another
repository.

### The two new tools

| Tool (OpenAPI operation) | GitHub call | Used by | Fixed in Terraform, never by a caller |
| --- | --- | --- | --- |
| `create_study_log_issue` | `POST /repos/<owner>/<repo>/issues` | the **approval endpoint only**, never the model | the repository; the label `study-log` (an enum with one value) |
| `find_study_log_issues` | `GET /repos/<owner>/<repo>/issues?labels=study-log` | reconciliation before a retry | the repository; the label |

The 5a allow-list grows to four tools in **two classes**:
- **model tools:** `search_course_material` and `aws_whats_new`, as before;
- **app-only tools:** the two GitHub tools. The app checks them at discovery like the others
  and fails closed, but **no Strands agent is ever given them**. A test proves that.

### Human approval: propose, approve, then execute

```text
model drafts  ->  code checks  ->  learner sees the exact text  ->  learner approves
              ->  code sends that same text, once
```

- **The model has no say in the write.** It cannot decide to post, cannot change the target
  repository, and cannot send anything except text the learner has approved.
- **Approval is tied to content.** The draft carries a `content_sha256`. The approval request
  must send the same hash, or it gets `409`. This stops a draft from changing between the moment
  the learner reads it and the moment they approve it (a time-of-check to time-of-use gap).
- **Drafts expire** after 24 hours (`410`). A rejected draft can never be sent.

### Idempotency and the "unknown outcome" problem

GitHub's create-issue call is **not idempotent**: sending it twice makes two issues. We handle
three cases:

1. **Double click, or two tabs.** The log moves from `approved` to `sending` with a DynamoDB
   **conditional write**. Only one request wins. The other gets the current state back and
   sends nothing.
2. **Repeat after success.** Approving or retrying a log that is already `sent` returns the same
   issue. Nothing is sent again.
3. **Timeout: did GitHub create it or not?** The log becomes `unknown`. Each issue body carries
   a marker, `study-log-id: <log_id>`. A retry first calls `find_study_log_issues` and looks for
   that marker:
   - if the marker is found, the log becomes `sent` with that issue;
   - if it is not found, the issue is created now.

   This is the general pattern for writes to APIs without idempotency keys: **look up by a key
   you embedded, before you write again**.

### The audit trail

Each log has append-only event items in the plan's partition:
- **events:** `drafted`, `approved` or `rejected`, `sending`, then `sent`, `failed` or `unknown`,
  and `reconciled`;
- **each event records:** time, actor (the learner ID, `agent` or `system`), content hash,
  GitHub status code, issue number;
- **how it is written:** each state change and its event are written in one
  `TransactWriteItems`, so the state and the history cannot disagree.

Traces show the same steps (ADR 0003). Logs never contain the issue text or the token.

### Untrusted model output going outside

A GitHub issue is a public action, so code checks the draft before the learner sees it:
- **length:** title 1 to 80 characters, body at most 2,000;
- **no `@mentions`:** they would notify real GitHub users;
- **no HTML;**
- **no links:** the only exceptions are the plan's own citation links and AWS update links;
- **no learner ID.**

A draft that fails the checks is replaced by a **template draft**, labelled "template". The
learner's optional note (at most 280 characters) goes through the same checks.

## 3. Data flow

```mermaid
flowchart LR
    subgraph Browser
        UI["Plan page: Draft study log, preview, Approve and post, history"]
    end

    subgraph API["FastAPI on your machine"]
        EP["Study log endpoints"]
        DRAFTER["Study log drafter: agent with no tools"]
        CHECK["Draft checks: plain code"]
        SENDER["Sender: state machine, conditional writes"]
        GC["Tool gateway client: allow-list, app-only class"]
    end

    subgraph AWS
        HAIKU["Bedrock: Claude Haiku 4.5"]
        DDB[("DynamoDB: LOG items and audit events")]
        GW["AgentCore Gateway: IAM inbound auth"]
        VAULT["AgentCore Identity token vault: API-key provider"]
        SM[("Secrets Manager: the token")]
    end

    GH["GitHub REST API: sandbox repo"]

    UI -->|"1. draft"| EP
    EP -->|"2. progress, goal, note"| DRAFTER
    DRAFTER <-->|"3. one model turn"| HAIKU
    DRAFTER -->|"4. title, body"| CHECK
    CHECK -->|"5. draft and content hash, status awaiting_approval"| DDB
    EP -->|"6. exact preview"| UI
    UI -->|"7. approve with content hash"| EP
    EP --> SENDER
    SENDER -->|"8. conditional: approved to sending"| DDB
    SENDER -->|"9. create_study_log_issue"| GC
    GC -->|"10. tools/call, SigV4"| GW
    GW -->|"11. read key"| VAULT
    VAULT --- SM
    GW -->|"12. POST issues, Bearer token"| GH
    SENDER -->|"13. sent with issue number, or failed or unknown, plus event"| DDB
    EP -->|"14. issue link"| UI
```

| Learner action | API call | What it does |
| --- | --- | --- |
| Presses **Draft study log** | `POST /plans/{id}/study-logs` | Agent drafts, code checks, stores `awaiting_approval`, returns the exact preview and hash |
| Presses **Approve and post** | `POST /plans/{id}/study-logs/{log_id}/decision` with `approve` and the hash | Sends once; returns `sent` and the link, or `failed` or `unknown` |
| Presses **Discard** | Same endpoint, `reject` | Stores `rejected`; it can never be sent |
| Presses **Try again** | `POST /plans/{id}/study-logs/{log_id}/retry` | Only from `failed` or `unknown`; reconciles first |
| Opens **Study log history** | `GET /plans/{id}/study-logs` | Lists logs with status, link and audit events |

## 4. API flow (draft)

### 4.1 Draft

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant DR as Drafter agent
    participant H as Haiku
    participant DB as DynamoDB

    L->>API: POST /plans/{id}/study-logs {note?}
    alt Not the plan's owner, or unknown plan
        API-->>L: 404
    else A draft is already awaiting approval
        API-->>L: 409 with that draft
    end
    API->>DR: Goal, topics done and next, note (untrusted)
    DR->>H: One turn, no tools, prompt study_log_v1
    H-->>DR: title, body
    DR->>API: Draft
    alt Passes the checks
        API->>API: Add the marker, compute content_sha256
    else Fails the checks, model error or timeout
        API->>API: Template draft, source template, reason recorded
    end
    API->>DB: Transaction: LOG item awaiting_approval and event drafted
    API-->>L: 201 repo, title, body, content_sha256, expires_at
```

### 4.2 Approve and post

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant DB as DynamoDB
    participant GC as Tool gateway client
    participant GW as AgentCore Gateway
    participant V as Identity token vault
    participant GH as GitHub

    L->>API: POST .../decision {approve, content_sha256}
    alt Hash differs
        API-->>L: 409
    else Expired
        API-->>L: 410
    else Already sent
        API-->>L: 200 the same issue, nothing sent
    end
    API->>DB: Conditional: awaiting_approval to sending, events approved and sending
    alt Condition failed: another request won
        API-->>L: 200 current state, nothing sent
    end
    API->>GC: create_study_log_issue(title, body, labels study-log)
    GC->>GW: tools/call, SigV4 with the app role
    GW->>V: GetResourceApiKey with the gateway role
    V-->>GW: Token, never returned to the app
    GW->>GH: POST /repos/owner/repo/issues, Authorization Bearer
    alt 201 Created
        GH-->>GW: number, html_url
        GW-->>GC: Result
        API->>DB: sent, issue number and URL, event sent
        API-->>L: 200 sent with the link
    else 401, 403, 404, 422 or 429
        API->>DB: failed with reason, event failed
        API-->>L: 502 failed: reason, retry allowed or not
    else Timeout or Gateway unreachable
        API->>DB: unknown, event unknown
        API-->>L: 502 unknown: try again to check
    end
```

### 4.3 Retry with reconciliation

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant DB as DynamoDB
    participant GW as Gateway to GitHub

    L->>API: POST .../retry
    API->>DB: Conditional: failed or unknown to sending
    alt Was unknown
        API->>GW: find_study_log_issues (label study-log, newest first)
        alt Marker study-log-id found
            API->>DB: sent with that issue, event reconciled
            API-->>L: 200 sent, no second issue
        end
    end
    API->>GW: create_study_log_issue
    Note over API,GW: Then the same branches as 4.2
```

## 5. Where it sits, and what we leave out

Left out of 5b:
- **editing a draft in the browser.** To change it, discard it and draft again with a new note;
- **OAuth and a GitHub App acting for each learner (3-legged OAuth):** this needs sign-in
  (Slice 8);
- **AgentCore Policy (Cedar) on the Gateway:** a second gate, for example "create only with
  label `study-log`". It costs $0.000025 per check. The fixed paths and the enum already cover
  5b. Policy is noted for Slice 6;
- **Gateway interceptors;**
- **any write chosen by the model;**
- **closing or editing issues;**
- **other learners' repositories.**

## 6. Alternatives and trade-offs

| Option | For | Against | Proposal |
| --- | --- | --- | --- |
| OpenAPI target + API-key provider; the Gateway injects the token | The token never reaches our code; teaches outbound auth; no Lambda | Header and prefix must be right, and GitHub requires a `User-Agent`, which needs an early spike | **Use** |
| Lambda target that fetches the key itself | Full control of headers and retries | Lambda targets cannot use API-key outbound auth. The Lambda would need a workload identity and its own vault permissions, which is more code holding the token | Explain |
| App reads the token and calls GitHub directly | Simplest | The app holds a secret; no Gateway or Identity learning | No |
| Fine-grained personal access token, one repo, Issues read and write, 30-day expiry | Minutes to set up; tight scope | Tied to the owner's account; expires | **Use** |
| GitHub App with 3-legged OAuth | Production standard, per-user consent | Needs sign-in and a callback URL | Slice 8 or later |
| Agent drafts, code checks, learner approves | Teaches the safe "model proposes, human decides" pattern | One model call (about $0.003) | **Use** (owner decision D1) |
| Template only, no model | $0, deterministic | Not an agent feature | Fallback only |

## 7. Cost (ADR 0002)

Prices are from the [AgentCore pricing page](https://aws.amazon.com/bedrock/agentcore/pricing/),
read 2026-11-22.

| Item | Price | Per log or idle |
| --- | --- | --- |
| Haiku draft, one turn: about 1,500 input and 300 output tokens | $1 and $5 per million tokens | about $0.003 per draft |
| Gateway calls: `tools/call`, plus `tools/list` once | $0.005 per 1,000 | about $0.00001 |
| Gateway tool indexing: 4 tools instead of 2 | $0.02 per 100 tools per month | about $0.0008 per month idle |
| Identity, used through the Gateway | free | $0 |
| Secrets Manager secret created by Identity | $0.40 per secret per month (to confirm in the build) | **about $0.40 per month idle**, the largest idle item so far, still under the $1 ceiling |
| DynamoDB log and event items | on demand | negligible |

The cloud check is about 3 logs plus the least-privilege probes, about $0.02. It creates 2 or 3
issues in the sandbox repository.

**Pay-per-use policy:**
- `aws_bedrockagentcore_api_key_credential_provider` is added to the allow-list;
- the provider must take its key from `api_key_wo`, the write-only argument. A plan that sets
  the stored `api_key` attribute fails the check, so the token never lands in Terraform state.

## 8. Security, privacy and failure modes

- **The token:**
  - a fine-grained personal access token for the one sandbox repository: Issues read and write,
    Metadata read, a 30-day expiry;
  - supplied once at apply time (`TF_VAR_github_token`, write-only), never in `terraform.tfvars`,
    the repository, logs or traces;
  - rotation: change `api_key_wo_version` and apply again.
- **Least privilege after 5b:**
  - **app role:** `InvokeGateway` as before. **No** `GetResourceApiKey` and **no**
    `secretsmanager:GetSecretValue`, so the app cannot read the token;
  - **gateway role:** additionally, `GetResourceApiKey` on this one provider, and
    `GetSecretValue` on its secret only. The exact action list is checked against the
    outbound-auth page during the build;
  - **admin role:** none of the above.
- **Repository and visibility:**
  - the owner and repository are Terraform variables in the git-ignored `terraform.tfvars`;
  - the repository should be **private**. An issue holds the goal, topics and note, and never the
    learner ID.
- **Untrusted text:** the draft checks in section 2, applied to both the model's output and the
  learner's note.
- **Failures:**

  | Case | Result |
  | --- | --- |
  | GitHub `401`: token expired or revoked | `failed`, `credential_invalid`, retry not offered |
  | `403` or `404`: token lacks access, or wrong repository | `failed`, `not_permitted` |
  | `422` | `failed`, `rejected_by_github` |
  | `429` or a secondary rate limit | `failed`, `rate_limited`, retry offered |
  | Timeout or Gateway down | `unknown`; a retry reconciles first |
  | GitHub tools missing from `tools/list` | drafting still works; approval returns `503`; nothing is sent |

## 9. What to observe while we build

- **AgentCore console → Identity:** the API-key provider and its Secrets Manager ARN, but not
  the value.
- **AgentCore console → Gateway → targets:** a second target, OpenAPI, with outbound auth
  *API key*.
- **Terraform state:** `terraform state show` on the provider shows no token.
- **A Langfuse trace of an approval:** `study_log.decision` → `gateway.call
  create_study_log_issue` → `study_log.sent`.
- **DynamoDB:** the `LOG#…` item and its `…#EVENT#…` items.
- **GitHub:** the issue in the sandbox repository, with its `study-log` label and the marker.

## 10. Read first

- [Gateway outbound authorization](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-outbound-auth.html)
- [Add an API-key credential provider](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/identity-add-api-key.html)
- [AgentCore Identity overview](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/identity.html)
- [GitHub REST: create an issue](https://docs.github.com/en/rest/issues/issues#create-an-issue)
- [GitHub fine-grained personal access tokens](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens)
- [Terraform write-only arguments](https://developer.hashicorp.com/terraform/language/resources/ephemeral#write-only-arguments)

## 11. Decisions for the owner

| # | Question | Proposed default |
| --- | --- | --- |
| D1 | Who writes the draft? | The agent (Haiku, one turn, no tools), with a template fallback |
| D2 | Can the learner edit the draft? | No. They discard it and draft again with a note |
| D3 | Draft lifetime | 24 hours |
| D4 | Limits | 1 draft awaiting approval per plan; at most 3 posted logs per plan per day |
| D5 | Token | Fine-grained personal access token, one private sandbox repo, Issues read and write, 30 days |
| D6 | Token into AWS | Terraform write-only `api_key_wo`, from `TF_VAR_github_token` at apply time |
| D7 | AgentCore Policy (Cedar) | Left out of 5b and noted for Slice 6 |
| D8 | `--fake` and `--local` | An in-process fake GitHub with numbered issues and an `example.invalid` link. Only the opt-in cloud test posts a real issue |
