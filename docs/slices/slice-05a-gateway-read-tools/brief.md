# Slice 5a brief: read-only tools through AgentCore Gateway

- **Status:** validated by the owner on 2026-11-22.
- **Documents:**
  - `learning-brief.md`;
  - `acceptance-criteria.md` (approved 2026-11-22);
  - `implementation-evidence.md`;
  - `learning-debrief.md`, with a step-by-step diagram for each call.

## Outcome

- **Recent AWS updates.** A new plan can show **Recent AWS updates** under a topic: real AWS
  What's New announcements that the agent found and attached. They are checked like citations.
- **Both tools behind the Gateway.** In the cloud, course search and the updates lookup run
  behind an **AgentCore Gateway**. The app reaches it over MCP, signing each request with SigV4
  using its own role; the Gateway invokes a **Lambda** that does the work.
- **Least privilege.** The app role has lost `bedrock:Retrieve`. Only the tool Lambda can query
  the Knowledge Base.
- **Allow-list.** The app discovers the tools once, checks them against its allow-list, and fails
  closed if they differ.
- **Same code everywhere.** `--fake` and `--local` run the same tool code in-process, with an
  offline sample of the feed.

## What the learner and admin do

| Action | API call | What happens in 5a |
| --- | --- | --- |
| Create or revise a plan | `POST /plans`, `POST /plans/{id}/revisions` | The agent searches through the Gateway and may look up updates once. Activities gain `updates` |
| Open a plan or a version | `GET /plans/{id}`, `GET /plans/{id}/versions/{n}` | The stored `updates` are returned and shown as links (`https://aws.amazon.com` only) |
| Admin test search | `POST /admin/subjects/{subject_id}/search` | Goes through the Gateway's `search_course_material`. Returns `503` if the Gateway is down |

## Where the data lives and moves

```mermaid
flowchart LR
    subgraph Browser
        UI["Plan page: sources and Recent AWS updates"]
    end

    subgraph API["FastAPI on your machine"]
        EP["POST /plans, revisions, admin search"]
        AGENT["Plan explainer agent: two narrow tools"]
        GC["Tool gateway client: one per process, discovers once"]
        CHECK["Citation and update check: plain code"]
    end

    subgraph AWS
        GW["AgentCore Gateway study-planner-tools: IAM inbound auth, /mcp"]
        FN["Lambda study-planner-tools: Python 3.13, arm64"]
        KB["Knowledge Base"]
        LOGS[("CloudWatch Logs, 7 days: tool, count, duration only")]
        HAIKU["Bedrock: Claude Haiku 4.5"]
        DDB[("DynamoDB: activities with citations and updates")]
    end

    FEED["aws.amazon.com What's New RSS: fixed URL"]

    UI -->|"1. create plan"| EP
    EP -->|"2. goal, topics"| AGENT
    AGENT <-->|"3. model turns"| HAIKU
    AGENT -->|"4. search(query) or recent_aws_updates(query)"| GC
    GC -->|"5. tools/list once, then tools/call, SigV4 with the app role"| GW
    GW -->|"6. invoke through the gateway role"| FN
    FN -->|"7a. Retrieve with the subject filter"| KB
    FN -->|"7b. GET, 3 s timeout"| FEED
    FN -.->|"log"| LOGS
    AGENT -->|"8. answer with citations and update IDs"| CHECK
    CHECK -->|"9. store"| DDB
    EP -->|"10. plan"| UI
```

### Who may do what after 5a

| Role | May | May not |
| --- | --- | --- |
| `study-planner-app` | `InvokeGateway` on this gateway | `bedrock:Retrieve`; invoke the Lambda |
| `study-planner-gateway` (assumed by AgentCore) | `lambda:InvokeFunction` on the tool Lambda | anything else |
| `study-planner-tools` (the Lambda) | `bedrock:Retrieve` on our Knowledge Base; write its own logs | invoke models; reach other data |
| `study-planner-admin` | ingestion as before | `InvokeGateway` (`403`) |

## Measured in AWS (2026-11-22)

- **Terraform:** 8 resources added and 1 changed in **29 s**.
- **Least privilege:** 25/25.
- **Discovery:** the real `tools/list` returned
  `study-planner-tools___search_course_material` and `study-planner-tools___aws_whats_new` with
  the expected schemas.
- **Plans:** 4 Haiku plans were created, all from the agent and all cited. In 2 of them the agent
  looked up updates and attached real announcements, for example "AgentCore runtime instances
  now support Amazon EC2 G7 instances" (2026-11-20).
- **Cost:** about $0.013 per plan.
- **Defects found and fixed:** two duplicate-discovery bugs. Tool discovery now happens once
  per process.

## How to run

```bash
./scripts/run-app.sh                 # tool code in-process, offline feed, $0
./scripts/run-app.sh --cloud         # AgentCore Gateway, live feed
./scripts/verify-slice-05a.sh        # offline gates
./scripts/verify-least-privilege.sh  # AWS: Retrieve denied, Gateway allowed
```
