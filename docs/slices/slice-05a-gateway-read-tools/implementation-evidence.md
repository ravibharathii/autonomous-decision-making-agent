# Slice 5a implementation evidence

- **Date:** 2026-11-22.
- **Branch:** `slice-03a-aws-baseline-observability`, after the Slice 4c commit `e9fe292`.
- **Approval:** the owner approved the acceptance criteria and their defaults on 2026-11-22:
  - at most 1 updates lookup per plan, returning up to 5 results from the last 90 days, with a
    3 s timeout;
  - at most 2 updates per topic, and an invented update ID gives the `update_invalid` fallback;
  - one Lambda serves both tools;
  - IAM inbound authorization;
  - the app role loses `bedrock:Retrieve`;
  - `--fake` and `--local` use an offline feed.
- **Dependencies:**
  - `mcp>=2.3,<3` is now declared. It was already installed through `strands-agents`, so the
    lockfile gained only the declaration.
  - The Terraform provider `hashicorp/archive` 2.8.1 was added.
- **AWS change, approved by the owner:** 8 resources and 1 in-place change.

## TDD cycles

| Cycle | Scope | Red observed | Green |
| --- | --- | --- | --- |
| 1 | Tool package `study_planner_tools`, which is the Lambda code: feed parsing and matching (90 days, top 5, malformed items skipped), a fixed URL with timeout, Knowledge Base search mapping, dispatch by Gateway tool name, input refusal, content-free logs (AC-04, AC-05) | `ModuleNotFoundError: study_planner_tools` | 19 tests at 100% |
| 2 | `UpdatesLookup`, validation (`update_invalid`), a feed failure that is not a fallback, the Strands `recent_aws_updates` tool limited to 1 call, generic `LoopLimits` per tool, the fake explainer, prompt v5 (AC-04) | `ImportError: AwsUpdate` | 15 tests; 5 updated to prompt v5 |
| 3 | Tools port: MCP against an in-process `MCPServer` (discovery, allow-list, fail closed, tool errors as data, unreachable), local in-process tools, `GatewayRetriever`, SigV4 signing, factory (AC-02, AC-03) | `ModuleNotFoundError: tool_gateway` | 12 tests, then 4 more for coverage |
| — | Real streamable HTTP with SigV4 against a local MCP server that refuses unsigned requests | Written with the code | 2 integration tests |
| 4 | Storage and API: updates persisted on activities, `updates` in responses, revisions, broken tools, admin search `503`, one client built on first use (AC-03, AC-04) | 6 failed | 6 contract tests, 1 integration test; 5 existing tests updated |
| 5 | Terraform matches the allow-list and subjects; the roles are least privilege; the policy checks gateway authorization and bans provisioned concurrency (AC-01, AC-06) | `tools.tf` missing | 7 + 3 infra tests |
| 6 | Page: Recent AWS updates as links only for `https://aws.amazon.com` (AC-08) | 1 failed | 101 frontend tests at 100% |
| — | Browser journey: a plan with Recent AWS updates, kept after a refresh | Not observed separately | 14 Chromium tests |
| — | Defect: concurrent first calls each ran `tools/list` | 1 failed | Fixed with a lock |
| — | Defect: course search and updates used two separate Gateway clients | 1 failed | Fixed: one client shared per process |

## Final offline verification

`./scripts/verify-slice-05a.sh` exited 0, with no AWS calls and no cost.

- **Infrastructure:** checkov 91 passed, 0 failed, 21 skipped. Each new skip carries a reason in
  `tools.tf`.
- **Backend:** ruff and strict mypy clean (33 files); 430 tests at 100% statements and branches.
  After the two fixes there are 432 tests, still at 100%.
- **Frontend:** lint and typecheck clean; 0 npm vulnerabilities; 101 tests at 100%.
- **Browser:** Chromium 14 passed, 1 skipped.
- **Traces:** Langfuse received the browser journey's trace.

## AWS change (approved by the owner)

- **`make cloud-plan`:** 8 to add, 1 to change, 0 to destroy. The pay-per-use policy passed.
  - Added: the gateway, the gateway target, the Lambda, its log group, the `study-planner-tools`
    and `study-planner-gateway` roles, and their two policies.
  - Changed: the app policy, which drops Retrieve and adds InvokeGateway.
  - The Lambda zip is 9 KB and holds only the 5 files of `study_planner_tools`.
- **`make cloud-apply`:** 29 s.
- **`./scripts/verify-least-privilege.sh`:** **25/25 PASS**. New or changed checks:
  - *app: Retrieve from our Knowledge Base (only via the Gateway): denied*;
  - *app: call the tool Gateway (signed MCP initialize): allowed*;
  - *app: invoke the tool Lambda directly: denied*;
  - *admin: call the tool Gateway: denied* (`HTTP 403`).

## Cloud verification (approved by the owner)

**Direct checks as the app role:**
- `tools/list` returned `study-planner-tools___aws_whats_new` (required `query`) and
  `study-planner-tools___search_course_material` (required `query`, `subject_id`; plus `limit`).
- `aws_whats_new("Amazon Bedrock AgentCore")` took 1.78 s and returned 3 live announcements from
  2026-11-19 to 2026-11-21.
- Course search returned 3 cited chunks, the top one "AgentCore Runtime" at score 0.884.
- An unknown subject was refused with `{"error": "Unknown subject"}`.

| Plan (Haiku, through the Gateway) | Result |
| --- | --- |
| "Deploy an agent on AgentCore Runtime with memory" | agent, 8,361 / 1,017 tokens, 3 searches, 9.7 s. AgentCore Runtime gets the update "AgentCore runtime instances now support Amazon EC2 G7 instances" (2026-11-20). Trace `e3ff2f99d3bbeea8dd4cbdf031399e2f` |
| "Build agents with tools exposed through AgentCore Gateway" | agent, 7,743 / 1,005 tokens, no updates lookup (the model's choice). Trace `dc3a3e3236b94c4f00397e66433d26e5` |
| "Use AgentCore Memory and Runtime in a production agent" (after fix 1) | agent, 8,370 / 1,073 tokens; updates on 2 topics; 2 `tools/list` spans, which revealed defect 2. Trace `15af42173f5b43cc799a7e8c5f37ac41` |
| "Ship a memory-backed agent on AgentCore Runtime" (after fix 2) | agent, 7,746 / 992 tokens; **1** `tools/list`, 3 `gateway.call`. Trace `b0b60345425ecbd67e9d9150f586c6ab` |
| Admin test search through the Gateway | `200`, top result "AgentCore Gateway" at score 0.887 |

**Lambda logs:**
- 19 invocations;
- every line is `tool=… results=N duration_ms=…`, plus one `refused_or_failed` line from the
  unknown-subject probe;
- no query or result text.

**App log:** no learner ID and no goal text.

**Cost:**
- 4 Haiku plans, 32,220 input and 4,087 output tokens: about $0.052;
- Gateway calls (about 30) and Lambda: fractions of a cent;
- idle cost: about $0.0004 per month for 2 indexed tools.

## Acceptance criteria evidence

- **AC-01:**
  - Terraform plan and apply;
  - infra tests: IAM inbound authorization, MCP protocol, tool schemas equal to `ALLOWED_TOOLS`,
    subjects equal to the curricula, 7-day logs;
  - policy tests;
  - checkov.
- **AC-02:**
  - in-process MCP tests: discovered once, short names, an extra tool ignored and logged,
    missing or changed tools fail closed, unreachable means unavailable;
  - concurrency test;
  - shared-client test;
  - cloud `tools/list` and traces.
- **AC-03:**
  - contract test: admin `503`;
  - backend tests: aws course material requires `TOOLS_BACKEND=gateway`, and `GatewayRetriever`
    maps results;
  - cloud: plans cited and admin search `200`;
  - least privilege: Retrieve denied.
- **AC-04:**
  - domain and loop tests: one lookup, a second cancelled, IDs recorded, invented IDs give
    `update_invalid`, a feed failure is not a fallback;
  - contract and browser tests;
  - cloud: 2 plans with real updates.
- **AC-05:** tool package tests, the cloud bad-subject refusal, and the Lambda log lines.
- **AC-06:** least privilege 25/25, plus infra tests for the gateway and Lambda roles.
- **AC-07:**
  - span tests: `gateway.list_tools` and `gateway.call` with tool, status and results;
    `updates.lookup`; `plan.update_ids`;
  - Lambda and app logs are content-free.
- **AC-08:** page test (https and `aws.amazon.com` only; lookalike hosts, `http` and invalid URLs
  shown as text) and the browser journey.
- **AC-09:** the gates above; no test calls AWS or the internet; prompt `plan_explainer_v5`.

## Decisions made while building (for the owner's review)

1. **Course search in `--fake` and `--local` still uses the local retriever directly.** The
   in-process tools run the Lambda's search with a local retriever only when called through the
   port. The offline feed is the same code as the cloud feed tool.
2. **The admin's test search also goes through the Gateway.** That is what allows the app role
   to lose Retrieve completely.
3. **A Gateway tool error is data, not an exception.** A failure to reach the Gateway raises an
   error, so course search falls back with `retrieval_error`. For updates, the model is told
   updates are unavailable.

## Defects found and resolved

1. **Each of the 4 parallel tool calls in the first turn ran its own `tools/list`.** Seen as 4
   discovery spans in the first cloud trace. Fixed with a lock, with a concurrency test.
2. **Course search and updates had separate Gateway clients,** so each discovered the tools
   separately. Seen as 2 discovery spans after fix 1. Fixed with one shared client, with a test.
3. **A feed fixture used raw HTML inside the XML.** Real feeds use CDATA. The fixture was fixed;
   the code needed no change.
4. **Ruff line length** in a new policy test.

## Things learned

- With IAM inbound authorization, the Gateway is reached with plain SigV4 for the service
  `bedrock-agentcore`. The `403` for the admin role arrives at the HTTP layer, before MCP.
- The Gateway names Lambda tools `<target>___<tool>`, and the Lambda reads the name from
  `client_context`.
- MCP Python SDK 2.x renamed FastMCP to `MCPServer`, uses snake_case result fields
  (`is_error`, `structured_content`) and `httpx2`. An in-process `Client(server)` makes
  protocol-level tests easy.
- A model treats an optional tool as optional: Haiku looked up updates in half of the plans.
