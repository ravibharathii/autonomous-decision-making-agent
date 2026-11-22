# Slice 5a learning debrief: read-only tools through AgentCore Gateway

## 1. What was built

`brief.md` shows where the data lives and moves, and who may do what. This section walks through
each call step by step, as measured in the cloud run.

### 1.1 `POST /plans`: the agent's tools go through the Gateway

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant AG as Plan explainer agent
    participant GC as Tool gateway client
    participant GW as AgentCore Gateway
    participant FN as Tool Lambda
    participant H as Haiku

    L->>API: POST /plans
    API->>AG: Goal, topics, budget (prompt plan_explainer_v5)
    AG->>H: Turn 1
    H-->>AG: 3x search_course_material and 1x recent_aws_updates, in one turn
    AG->>GC: 4 calls in parallel
    Note over GC: First use in this process: a lock makes 1 tools/list, not 4
    GC->>GW: MCP tools/list, SigV4 with the app role
    GW-->>GC: study-planner-tools___search_course_material, ___aws_whats_new
    alt Allow-listed tools missing or their inputs changed
        GC-->>AG: ToolUnavailableError
        API-->>L: 201 baseline, fallback retrieval_error
    end
    GC->>GW: MCP tools/call x4, subject and limit set by the server
    GW->>FN: Invoke, tool name in client_context
    FN-->>GW: Chunks, or up to 5 announcements
    GW-->>GC: Results
    GC-->>AG: Recorded: chunk IDs for citations, update IDs for updates
    AG->>H: Turn 2 with the results
    H-->>AG: Explanations, weights, citations, update IDs
    AG-->>API: Structured answer
    alt Every citation and update ID was returned in this run
        API-->>L: 201 agent plan with Sources and Recent AWS updates
    else An invented ID
        API-->>L: 201 baseline, citation_invalid or update_invalid
    end
```

The agent may call `recent_aws_updates` at most once per plan. A second call in the same plan
is cancelled, and the model is told so.

### 1.2 Inside the Gateway and the Lambda

```mermaid
sequenceDiagram
    autonumber
    participant GC as Tool gateway client
    participant GW as AgentCore Gateway
    participant FN as Lambda study-planner-tools
    participant KB as Knowledge Base
    participant RSS as What's New feed

    GC->>GW: POST /mcp tools/call, Authorization AWS4-HMAC-SHA256 for bedrock-agentcore
    alt Caller lacks bedrock-agentcore:InvokeGateway
        GW-->>GC: 403, for example the admin role
    end
    GW->>FN: Invoke with the gateway role. event = arguments, client_context = tool name
    alt search_course_material
        FN->>FN: Check subject, query and limit (limit capped at 5)
        FN->>KB: Retrieve with the subject filter
        KB-->>FN: Chunks
    else aws_whats_new
        FN->>RSS: GET the fixed URL, 3 s timeout, 5 MB cap
        RSS-->>FN: RSS
        FN->>FN: Match words, last 90 days, newest and most relevant first, top 5
    else Unknown tool or bad input
        FN-->>GW: error, nothing called
    end
    FN-->>GW: results or error
    Note over FN: Logs tool=..., results=N, duration_ms only
    GW-->>GC: MCP result, JSON text
```

### 1.3 `POST /admin/subjects/{subject_id}/search`

```mermaid
sequenceDiagram
    autonumber
    actor A as Admin
    participant API as API
    participant GC as Tool gateway client
    participant GW as AgentCore Gateway

    A->>API: Test search (admin token)
    API->>GC: search_course_material: subject, query, limit
    GC->>GW: tools/call, the same client as the agent's
    alt Gateway answers
        GW-->>GC: Chunks
        API-->>A: 200 ranked chunks
    else Gateway down or tools changed
        API-->>A: 503 "Course material search is unavailable"
    end
```

## 2. Features and how they behaved

- **Gateway = MCP endpoint plus targets.** One `aws_bedrockagentcore_gateway`, plus one Lambda
  target carrying two inline tool schemas. The Gateway prefixes each tool with the target name
  and three underscores.
- **IAM inbound authorization.** SigV4 was enough. No tokens or secrets were stored. The admin
  role got `403`, and the app role got `200`.
- **Narrow contract, not raw discovery.** The model saw two small Strands tools. The app
  discovered the Gateway's tools, checked them, and forwarded the calls. The server-fixed
  subject, limits and citation checks from Slice 3c all still held.
- **Optional tools are optional.** Haiku looked up updates in 2 of 4 plans. When it did, it
  attached 1 or 2 relevant announcements and invented none.
- **Moving the Retrieve permission.** The app role lost `bedrock:Retrieve`, and least privilege
  shows the denial. The Lambda's role is the only one that can search the Knowledge Base.

## 3. Walkthrough

1. **AgentCore console → Gateways → `study-planner-tools`:** inbound authorization *IAM*, one
   target with two tools, and the gateway URL.
2. **Lambda console → `study-planner-tools`:** its environment (Knowledge Base ID and subjects)
   and its log group with 7-day retention. Each log line is `tool=… results=… duration_ms=…`.
3. **Langfuse, trace `e3ff2f99d3bbeea8dd4cbdf031399e2f`:**
   - `gateway.list_tools`;
   - 3× `gateway.call search_course_material`;
   - `updates.lookup` → `gateway.call aws_whats_new`;
   - `plan.validate`, with `plan.update_ids`.

   This trace still shows 4 `gateway.list_tools` spans, from before the fix. Trace
   `b0b60345425ecbd67e9d9150f586c6ab` shows 1.
4. **IAM:** the app role's statement `InvokeToolGatewayOnly`, the gateway role's
   `InvokeToolLambdaOnly`, and the tools role's `SearchCourseMaterialOnly` and `OwnLogsOnly`.

## 4. Measured

| Item | Result |
| --- | --- |
| Terraform apply | 8 added, 1 changed in 29 s (target 10 s, Lambda 15 s, gateway 3 s) |
| Least privilege | 25/25 |
| Live feed lookup through the Gateway | 1.8 s, the first call in a new process |
| Course search through the Gateway | about 0.3 s Lambda time per call |
| Plans (Haiku) | 4 agent plans, all cited; 2 with updates; 7,700 to 8,400 input and about 1,000 output tokens; 7.8 to 9.7 s |
| Cost | about $0.013 per plan; Gateway and Lambda fractions of a cent; idle cost about $0.0004 per month |
| Offline gates | 432 backend and 101 frontend tests at 100%, 14 browser tests |

## 5. What changes in production

- **JWT inbound authorization (Slice 8).** Real users and agents would carry tokens, and the
  Gateway can check claims per caller.
- **Gateway interceptors or a policy engine.** They can enforce tool allow-lists on the Gateway
  side too. This is the natural place for the approval check in 5b.
- **Tighter Lambdas.** Split the Lambda per tool so the feed tool has no Retrieve permission.
- **Feed caching.** Cache the feed for a few minutes, so a burst of plans does not fetch it
  repeatedly.
- **The agent's long-lived client.** Under AgentCore Runtime (Slice 7) the agent would keep one
  MCP session open instead of a new one per call.

## 6. Check your understanding

1. Why does the model not get the Gateway's tool list directly?
2. Which role does the Gateway use to call the Lambda, and why can the app not call the Lambda
   itself?
3. How does the Lambda know which tool was called?
4. What stops the model from making the Lambda fetch an arbitrary URL?
5. The first cloud plan made 4 `tools/list` calls. Why, and what fixed it?

## 7. Hands-on exercise

Remove the `aws_whats_new` schema from `tools.tf` in a scratch branch, and run
`./scripts/verify-slice-05a.sh`. The infra test fails, because Terraform and the allow-list
disagree. Put it back. Then, in the AgentCore console, look at the target's tools and match them
to `ALLOWED_TOOLS` in `tool_gateway.py`.

## 8. What Slice 5b builds on

5b adds the first **write**: a GitHub "study log" issue. It uses an AgentCore Identity API-key
credential provider and needs the learner's explicit approval, with idempotency and an audit
trail. The Gateway and tool client from 5a carry it, and the allow-list grows by one tool that
is only callable after approval.
