# Slice 5a acceptance criteria (approved by the owner on 2026-11-22, defaults accepted)

## AC-01: Gateway and tools by Terraform

Terraform creates:
- an `aws_bedrockagentcore_gateway` with MCP protocol and **IAM** inbound authorization;
- one Lambda target, `study-planner-tools`, with two tool schemas: `search_course_material`
  (`subject_id`, `query`, `limit`) and `aws_whats_new` (`query`);
- the tool Lambda (Python 3.13, no provisioned concurrency, a log group with 7-day retention);
- three roles: the gateway's role and the Lambda's role, plus changes to the app role.

The plan passes `terraform validate`, checkov and the pay-per-use policy. The policy gains
checks for Lambda (no provisioned concurrency) and gateway (inbound authorization is not
`NONE`). Idle cost stays below $0.01 per month.

## AC-02: Discovery with an allow-list, failing closed

- On first use, the app calls MCP `tools/list` on the Gateway, signed with SigV4 using the app
  role.
- It uses a tool only if its name is on the allow-list and its input schema has the expected
  required fields.
- Extra tools are ignored and their names logged.
- If an allow-listed tool is missing or its schema changed:
  - plan creation falls back with `retrieval_error`;
  - the admin test search returns `503`;
  - nothing calls an unchecked tool.

## AC-03: Course search through the Gateway

In `--cloud`, every course search (agent and admin test search) goes through the Gateway's
`search_course_material`. The Slice 3c contract is unchanged:
- the subject and the limit of 5 are set by the server;
- at most 3 searches and 4 turns;
- every citation must be a chunk returned in this run.

The app role no longer has `bedrock:Retrieve`.

## AC-04: Recent AWS updates

- **The tool.** The agent has a `recent_aws_updates(query)` tool:
  - the query is 1 to 100 characters;
  - the tool can be called at most once per plan; a second call is cancelled and the model is
    told so.
- **Server-fixed bounds.** The server sets:
  - the feed URL, as a code constant;
  - a 90-day window;
  - at most 5 results;
  - a 3 s timeout.
- **Each result** has an `update_id`, title, date and URL.
- **Validation.** Each activity may list up to 2 update IDs. An ID the tool did not return in
  this run makes the plan fall back with `update_invalid`.
- **Storage.** Updates are stored with the activity (title, URL, date) and returned by every
  plan and version endpoint.
- **Feed failure.** If the feed fails, the model is told, and the plan is created without
  updates. That is not a fallback.

## AC-05: The tool Lambda

- **Dispatch.** The handler reads the tool name from `bedrockAgentCoreToolName` (after the
  `___` prefix) and the arguments from the event.
- **Input errors.** An unknown tool, or invalid input such as an unknown subject, a missing
  query or a query over the length limit, returns an error and calls nothing.
- **Search.** It uses Retrieve with the subject filter and the limit; the limit is capped at 5.
- **Feed lookup.**
  - It only ever requests the fixed feed URL.
  - It matches the query against item titles and descriptions, case-insensitively.
  - It returns items from the last 90 days, newest first.
  - Malformed items are skipped.
- **Logs.** Each call logs the tool name, result count and duration only.

## AC-06: Least privilege

`verify-least-privilege.sh` passes, with these new or changed checks:
- **app role:**
  - `InvokeGateway` on our gateway is allowed;
  - `bedrock:Retrieve` on our Knowledge Base is now **denied**;
  - invoking the tool Lambda directly is denied;
- **admin role:** `InvokeGateway` is denied;
- **roles that cannot be probed this way:** the gateway's role (invoke only the tool Lambda) and
  the Lambda's role (Retrieve on our Knowledge Base, no model access, its own logs) are checked
  by infra tests on the Terraform.

## AC-07: Visible in traces, private in logs

- **App spans:** `gateway.list_tools` and `gateway.call`, with the tool, status, duration and
  result count.
- **Update IDs:** recorded on `plan.validate`.
- **Content:** queries and results may appear in traces (ADR 0003), but never in app or Lambda
  logs.

## AC-08: UI

An activity shows **Recent AWS updates**: up to 2 links, each with a title and date.
- A link is shown only when it is `https` and its host is `aws.amazon.com`; otherwise the title
  is plain text.
- If there are no updates, the section is not shown.
- Plans from before this slice show no updates and need no migration.

## AC-09: Tests and modes

- **Coverage:** TDD with 100% backend and frontend coverage, including the `study_planner_tools`
  package.
- **No network in tests:** no test calls AWS or the internet.
- **Modes:**
  - `--fake`: the same tool functions in-process, with a canned feed;
  - `--local`: the same functions with the local retriever and a canned feed;
  - `--cloud`: the Gateway.
- **Offline gates:** `./scripts/verify-slice-05a.sh` runs all of them.
- **Browser:** a journey shows Recent AWS updates on a plan.
- **Prompt:** `plan_explainer_v5`.

## Defaults (approved)

- At most 1 `aws_whats_new` call per plan, 5 results, a 90-day window, a 3 s timeout, a query of
  at most 100 characters.
- At most 2 updates per activity.
- An invented update ID gives a baseline fallback (`update_invalid`), the same rule as
  citations.
- One Lambda serves both tools.
- IAM inbound authorization.
- The app role loses `bedrock:Retrieve`.
- `--local` uses a canned feed, so no internet is needed. Only the cloud Lambda reads the live
  feed.
