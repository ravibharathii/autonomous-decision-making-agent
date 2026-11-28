# Slice 4b brief: the next-best-activity agent with AgentCore Memory

- Status: Validated by the owner on 2026-11-21.
- Learning brief: `learning-brief.md`.
- Acceptance criteria: `acceptance-criteria.md` (approved 2026-11-21).
- Evidence: `implementation-evidence.md`.
- Debrief: `learning-debrief.md`, which has a step-by-step diagram for each API call.

## Outcome

An open plan has **What should I study next?**.

1. An agent proposes one topic, a session length and a reason.
2. Fixed rules check the proposal. If it breaks a rule, the next topic in plan order is shown
   instead, labelled as a fallback.
3. The learner's reactions are remembered in AgentCore Memory and shape later suggestions.
4. **Forget what you know about me** erases what was remembered.

## The three things the learner can do

| Learner action | API call | What it does |
| --- | --- | --- |
| Clicks **What should I study next?** | `POST /plans/{plan_id}/next-activity` | Recalls preferences, asks the agent, checks the rules, remembers what was suggested |
| Clicks *Good pick*, *Too hard* or *Not now* (optional note) | `POST /plans/{plan_id}/next-activity/feedback` | Remembers the reaction as a short-term event |
| Clicks **Forget what you know about me** | `DELETE /learner/memory` | Deletes the learner's long-term records and short-term events |

Every call sends the browser's anonymous `X-Learner-Id`. A plan can only be used by the learner
who created it; for anyone else the API returns `404`.

## Where the data lives and moves

```mermaid
flowchart LR
    subgraph Browser
        UI["Plan page"]
        ID[("localStorage: learnerId")]
    end

    subgraph API["FastAPI on your machine"]
        EP["Three endpoints"]
        AGENT["Strands agent"]
        TOOL["Tool: get_plan_progress"]
        RULES["Rule check: plain code, no model"]
    end

    subgraph AWS
        DDB[("DynamoDB: plan and progress")]
        HAIKU["Bedrock: Claude Haiku 4.5"]
        subgraph MEM["AgentCore Memory: study_planner_learners"]
            EVENTS[("Short-term events: one list per learner and plan, kept 30 days")]
            STRATEGY["USER_PREFERENCE strategy: runs on its own, about 1 minute later"]
            RECORDS[("Long-term records: /learners/learnerId/preferences")]
        end
    end

    ID -->|"X-Learner-Id"| UI
    UI -->|"1. HTTP request"| EP
    EP -->|"2. read plan and progress"| DDB
    EP -->|"3. recall preferences, max 2 s"| RECORDS
    EP -->|"4. goal, weekly minutes, preferences"| AGENT
    AGENT <-->|"5. model turns"| HAIKU
    AGENT -->|"6. reads progress"| TOOL
    AGENT -->|"7. proposed topic, minutes, reason"| RULES
    RULES -->|"8. allowed choice or fallback"| EP
    EP -->|"9. remember suggestion or reaction"| EVENTS
    EVENTS -.->|"10. background extraction"| STRATEGY
    STRATEGY -.->|"11. writes preference"| RECORDS
    EP -->|"12. JSON response"| UI
```

Solid arrows happen during a request. Dotted arrows happen afterwards, inside AWS, with no
request involved.

- **DynamoDB** is the system of record for plans and progress. The agent only reads it, through
  the tool.
- **Short-term events** record what was said: "I suggested X because Y", and "the learner said
  too hard: …". The app writes them.
- **Long-term records** hold what was learned, such as "prefers short hands-on labs of about
  30 minutes". AgentCore writes them, not the app.

## How memory changes a suggestion over time

This is the measured cloud run.

```mermaid
sequenceDiagram
    actor L as Learner
    participant API as API
    participant EV as Short-term events
    participant ST as USER_PREFERENCE strategy
    participant RC as Long-term records

    L->>API: Ask for the next activity
    API->>RC: Recall preferences
    RC-->>API: 0 records
    API-->>L: Strands Fundamentals, 104 min
    API->>EV: Event: suggested Strands Fundamentals, 104 min

    L->>API: React "Too hard", note "short hands-on labs, about 30 minutes"
    API->>EV: Event: the reaction and the note
    API-->>L: remembered = true

    Note over EV,RC: About 1 minute later (64 s measured), inside AWS
    ST->>EV: Read the new events
    ST->>RC: Write "Prefers short hands-on labs of about 30 minutes"

    L->>API: Ask again
    API->>RC: Recall preferences
    RC-->>API: 1 record
    API-->>L: Strands Fundamentals, 30 min, "hands-on labs to match your learning style"

    L->>API: Forget what you know about me
    API->>RC: Delete records
    API->>EV: Delete events
    API-->>L: 204, then the next suggestion is back to 104 min
```

## How to run

```bash
./scripts/run-app.sh                 # fake chooser, in-process memory, $0
./scripts/run-app.sh --cloud         # Haiku chooser, AgentCore Memory
./scripts/verify-slice-04b.sh        # offline gates
./scripts/verify-least-privilege.sh  # AWS: memory data plane only
```
