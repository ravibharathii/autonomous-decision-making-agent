# Slice 5a learning brief: read-only tools through AgentCore Gateway

- **Status:** approved by the owner on 2026-11-22, together with the acceptance criteria.
- **Owner decisions, 2026-11-22:**
  - Slice 5 is split into 5a (read-only tools) and 5b (a GitHub write with approval).
  - 5a has two tools: a new AWS What's New lookup, and the existing course search moved behind
    the Gateway.
- **Builds on:**
  - Slice 3b: the Knowledge Base;
  - Slice 3c: the bounded agent loop, with citations checked against what it retrieved.

## 1. What you will be able to do at the end

- **See recent AWS updates in your plan.** A new plan can show **Recent AWS updates** under a
  topic: up to 2 links to AWS What's New announcements that the agent found for that topic. The
  links are checked the same way citations are: the agent can only show an update that the tool
  actually returned.
- **Explain the tool path.** In the cloud, both tools run behind an **AgentCore Gateway**. The
  app reaches the Gateway over **MCP**, signed with its IAM role, and the Gateway calls a
  **Lambda** that does the work.
- **See the security gain.** The app role loses `bedrock:Retrieve`. Course search now happens
  only in the tool Lambda, so the app can no longer query the Knowledge Base directly.
- **Explain the main ideas:**
  - what a Gateway is;
  - what an MCP `tools/list` and `tools/call` are;
  - how IAM inbound authorization works;
  - how a Lambda target learns which tool was called;
  - why the app keeps a narrow, allow-listed contract instead of handing the model every tool
    the Gateway offers.

## 2. Features and concepts

### AgentCore Gateway

A managed **MCP server in front of your tools**. You register **targets**: Lambda, OpenAPI,
Smithy, API Gateway or other MCP servers. Clients then see one MCP endpoint:

```text
https://<gateway-id>.gateway.bedrock-agentcore.us-east-2.amazonaws.com/mcp
```

- `tools/list` returns every tool with its JSON input schema.
- `tools/call` runs one tool.
- For a Lambda target:
  - the tool's arguments arrive as the **event**;
  - the tool name arrives in `context.client_context.custom["bedrockAgentCoreToolName"]` as
    `<target>___<tool>`.

### Inbound authorization: IAM

The Gateway can authorize callers with a JWT, with IAM, or not at all. We use **IAM**:
- the app signs each MCP request with SigV4 using its assumed role;
- the role needs `bedrock-agentcore:InvokeGateway` on this gateway only;
- no tokens or secrets are stored anywhere.

JWT inbound authorization is the usual choice once real users sign in (Slice 8).

### Two tools, one Lambda

| Tool | What it does | Fixed by the server, never by the model |
| --- | --- | --- |
| `search_course_material` | Knowledge Base Retrieve, filtered by subject (moved from the app) | subject and result limit (5) |
| `aws_whats_new` | Reads AWS's public What's New RSS feed and returns announcements matching a short query | the feed URL (fixed in code, so there is no SSRF), a 90-day window, at most 5 results, a 3 s timeout |

The tool code lives in a new package, `study_planner_tools`, which is the Lambda's code.
`--fake` and `--local` run the **same functions in-process**, so every mode exercises the same
logic.

### A narrow contract on the app side

The model does **not** receive the Gateway's raw tool list:
1. The app calls `tools/list` once and checks that each **allow-listed** tool exists with the
   expected input fields. If one is missing or changed, the app **fails closed** (see below).
2. The model still sees two small Strands tools, with the subject, limits and validation fixed
   by the server:
   - `search_course_material(query)`;
   - `recent_aws_updates(query)`, at most **1** call per plan.
3. Each of those tools forwards to the Gateway with `tools/call`.

This keeps the Slice 3c guarantees: every citation and every update is checked against what was
actually returned in this run.

### What the learner sees

- Each activity may list up to 2 **Recent AWS updates**: title, date and a link (`https` only).
  They are stored with the plan, like citations, so the plan never changes afterwards.
- The plan explainer prompt becomes `plan_explainer_v5`.
- **Failure handling:**
  - an update ID that the tool never returned makes the whole plan fall back to the baseline,
    with reason `update_invalid`;
  - if the feed is down, the tool tells the model, and the plan simply has no updates. That is
    not a fallback.

## 3. Data flow

```mermaid
flowchart LR
    subgraph Browser
        UI["Plan page: sources and Recent AWS updates"]
    end

    subgraph API["FastAPI on your machine"]
        EP["POST /plans and admin test search"]
        AGENT["Plan explainer agent: two narrow tools"]
        GW["Gateway client: MCP over HTTPS, SigV4"]
        CHECK["Citation and update check: plain code"]
    end

    subgraph AWS
        GATEWAY["AgentCore Gateway: IAM inbound auth, /mcp"]
        LAMBDA["Lambda study-planner-tools"]
        KB["Knowledge Base"]
        HAIKU["Bedrock: Claude Haiku 4.5"]
        DDB[("DynamoDB: plan with citations and updates")]
    end

    FEED["aws.amazon.com What's New RSS feed"]

    UI -->|"1. create plan"| EP
    EP -->|"2. goal, topics"| AGENT
    AGENT <-->|"3. model turns"| HAIKU
    AGENT -->|"4. search or updates query"| GW
    GW -->|"5. tools/list once, then tools/call, signed with the app role"| GATEWAY
    GATEWAY -->|"6. invoke with tool name"| LAMBDA
    LAMBDA -->|"7a. Retrieve, subject filter"| KB
    LAMBDA -->|"7b. HTTPS GET, fixed URL"| FEED
    AGENT -->|"8. explanations, citations, update IDs"| CHECK
    CHECK -->|"9. store"| DDB
    EP -->|"10. plan"| UI
```

| Learner or admin action | API call | What changes in 5a |
| --- | --- | --- |
| Creates a plan | `POST /plans` | The agent searches through the Gateway and may look up recent updates; activities gain `updates` |
| Opens a plan or a version | `GET /plans/{id}`, `GET /plans/{id}/versions/{n}` | Returns the stored `updates` |
| Revises a plan | `POST /plans/{id}/revisions` | Same agent and tools as plan creation |
| Admin test search | `POST /admin/subjects/{subject_id}/search` (unchanged) | Goes through the Gateway's `search_course_material` in the cloud |

## 4. API flow (draft)

### 4.1 `POST /plans`, with the tools behind the Gateway

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant AG as Plan explainer agent
    participant GC as Gateway client
    participant GW as AgentCore Gateway
    participant FN as Tool Lambda
    participant H as Haiku

    L->>API: POST /plans
    API->>GC: First use: tools/list
    GC->>GW: MCP tools/list, SigV4
    GW-->>GC: Tools and input schemas
    alt An allow-listed tool is missing or changed
        GC-->>API: Fail closed
        API-->>L: 201 baseline plan, fallback retrieval_error
    end
    API->>AG: Goal, topics, budget
    AG->>H: Turn 1
    H-->>AG: search_course_material(query)
    AG->>GC: tools/call search, subject and limit set by the server
    GC->>GW: MCP tools/call
    GW->>FN: Invoke, tool name in client context
    FN-->>GW: Up to 5 chunks
    GW-->>GC: Result
    GC-->>AG: Chunks, recorded for citation checks
    H-->>AG: recent_aws_updates(query), at most once
    AG->>GC: tools/call aws_whats_new, window and limit set by the server
    GC->>GW: MCP tools/call
    GW->>FN: Invoke
    FN-->>GW: Up to 5 announcements, or a feed error
    GW-->>GC: Result
    GC-->>AG: Updates, recorded for checks
    AG->>H: Final turn
    H-->>AG: Explanations, weights, citations, update IDs
    AG-->>API: Structured answer
    alt Every citation and update was returned in this run
        API-->>L: 201 agent plan with sources and Recent AWS updates
    else Invented citation or update
        API-->>L: 201 baseline plan, citation_invalid or update_invalid
    end
```

### 4.2 The tool Lambda

```mermaid
sequenceDiagram
    autonumber
    participant GW as AgentCore Gateway
    participant FN as Tool Lambda
    participant KB as Knowledge Base
    participant RSS as What's New feed

    GW->>FN: event = arguments, client_context.custom.bedrockAgentCoreToolName
    alt search_course_material
        FN->>KB: Retrieve, subject filter, limit 5
        KB-->>FN: Chunks
        FN-->>GW: chunk_id, title, version, score, text
    else aws_whats_new
        FN->>RSS: GET the fixed feed URL, 3 s timeout
        RSS-->>FN: RSS items
        FN-->>GW: Up to 5 matches from the last 90 days
    else Unknown tool or invalid input
        FN-->>GW: Error, nothing called
    end
```

## 5. Where it sits, and what we leave out

Left out of 5a:
- **writes of any kind:** the GitHub issue, human approval and AgentCore Identity are all 5b;
- **Gateway interceptors and Cedar policies:** the app-side allow-list and IAM cover 5a.
  Interceptors are the natural place for 5b's approval checks;
- **JWT inbound authorization:** comes with sign-in in Slice 8;
- **semantic tool search:** with only two tools, it is not worth $0.025 per 1,000 calls;
- **giving the next-activity agent the updates tool:** possible later.

## 6. Alternatives and trade-offs

| Option | For | Against | Proposal |
| --- | --- | --- | --- |
| App-side narrow tools that forward to the Gateway | Keeps the server-fixed subject and limits, citation checks and loop limits; the model never sees more than it needs | The model does not "discover" tools; the app does, then checks them | **Use** |
| Give the model the Gateway's tools directly (Strands MCP tools) | True dynamic discovery, little code | The model picks the subject and limits; results cannot be recorded for citation checks without extra hooks | Explain in the debrief |
| IAM inbound authorization | No secrets; reuses the app role | Clients must sign with SigV4 | **Use** |
| JWT (Cognito) inbound authorization | Standard for users and agents | A user pool and tokens before there is sign-in | Slice 8 |
| One Lambda, two tools | One package, one role, one log group | Both tools share permissions (Retrieve is useless to the feed tool) | **Use**, documented |
| Two Lambdas | Each role is tighter | Twice the infrastructure | Mention |
| Keep search in the app | No change | The Gateway would teach only the feed tool | No: owner chose "Both" |

## 7. Cost (ADR 0002)

Prices are from the [AgentCore pricing page](https://aws.amazon.com/bedrock/agentcore/pricing/),
read 2026-11-22.

| Item | Price | Per plan (estimate) |
| --- | --- | --- |
| Gateway calls (`tools/list`, `tools/call`) | $0.005 per 1,000 | about 4 calls: $0.00002 |
| Gateway tool indexing | $0.02 per 100 tools per month | 2 tools: about **$0.0004 per month while idle**, well under the $1 idle ceiling |
| Lambda | free tier, then about $0.0000002 per request plus duration | negligible |
| Knowledge Base Retrieve | unchanged from Slice 3c | unchanged |
| Haiku: extra input for the feed results | about 1,500 tokens | about +$0.002 per plan |
| CloudWatch Logs for the Lambda | 7-day retention (enforced by the policy) | negligible |

The cloud check is about 3 plans plus least-privilege probes, about $0.05.

**Pay-per-use policy:** `aws_lambda_function`, `aws_bedrockagentcore_gateway` and
`aws_bedrockagentcore_gateway_target` are added to the allow-list.
- A Lambda must have no provisioned concurrency.
- A gateway must use IAM or JWT inbound authorization, never `NONE`.

The `hashicorp/archive` provider is added to zip the Lambda code.

## 8. Security, privacy and failure modes

- **SSRF:** the feed URL is a constant in code. The model supplies only a short query (at most
  100 characters), which is matched against feed titles and never used in a URL.
- **Least privilege after 5a:**
  - **app role:** `InvokeGateway` on this gateway only; **no** `bedrock:Retrieve`; no
    `lambda:InvokeFunction`;
  - **gateway role:** `lambda:InvokeFunction` on the tool Lambda only;
  - **Lambda role:** `bedrock:Retrieve` on our Knowledge Base, plus its own log group; no model
    access.
- **Untrusted results:** feed titles and descriptions go to the model as untrusted data, like
  passages. Links are shown only if they are `https` and come from `aws.amazon.com`.
- **Failures:**
  - **Gateway unreachable, or a tool missing from `tools/list`:** search fails, and plans fall
    back with `retrieval_error`, the Slice 3c rule.
  - **Feed down or slow:** the tool tells the model, and the plan has no updates.
  - **Lambda error:** it is returned to the model as a tool error.
- **Logs and traces:**
  - the Lambda logs only the tool name, result count and duration, never the query or results;
  - app traces get `gateway.list_tools` and `gateway.call` spans, with the tool, status and
    duration.

## 9. What to observe while we build

- The Terraform plan: the gateway, its target with two tool schemas, the Lambda and three roles.
- The MCP `tools/list` response, with tool names prefixed by the target name.
- A plan's Langfuse trace: `gateway.call search_course_material` and `gateway.call
  aws_whats_new` inside the agent turns.
- The Lambda's CloudWatch log lines, which are content-free.
- `verify-least-privilege.sh`: the app is now denied `bedrock:Retrieve`.

## 10. Read first

- [What is AgentCore Gateway](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway.html)
- [Gateway inbound authorization](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-inbound-auth.html)
- [Lambda targets](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-add-target-lambda.html)
- [Model Context Protocol: tools](https://modelcontextprotocol.io/specification/2025-06-18/server/tools)
