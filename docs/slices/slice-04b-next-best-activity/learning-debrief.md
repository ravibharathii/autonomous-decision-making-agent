# Slice 4b learning debrief: the next-best-activity agent with AgentCore Memory

## 1. What was built

The brief (`brief.md`) shows where the data lives and how memory changes a suggestion over time.
This section walks through each API call step by step.

### 1.1 The pieces

```mermaid
flowchart LR
    UI["Browser: plan page"] -->|"X-Learner-Id on every call"| API["FastAPI"]
    API --> DDB[("DynamoDB: plan and progress")]
    API --> AGENT["Strands agent with tool get_plan_progress"]
    AGENT <--> HAIKU["Bedrock: Claude Haiku 4.5"]
    API --> RULES["Rule check: plain code"]
    API --> EVENTS[("AgentCore short-term events")]
    API --> RECORDS[("AgentCore long-term records")]
    EVENTS -.->|"USER_PREFERENCE strategy, about 1 minute"| RECORDS
```

### 1.2 `POST /plans/{plan_id}/next-activity`: what should I study next?

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant UI as Browser
    participant API as API
    participant DB as DynamoDB
    participant RC as Long-term records
    participant AG as Strands agent
    participant H as Haiku
    participant EV as Short-term events

    L->>UI: Click "What should I study next?"
    UI->>API: POST /plans/{plan_id}/next-activity
    API->>DB: Read the plan and its progress
    DB-->>API: Topics and statuses
    Note over API: Not the owner: 404. Every topic done: plan_complete, no model call.
    API->>RC: Recall preferences, top 5, wait at most 2 s
    RC-->>API: Records, or none if Memory is slow or down
    API->>AG: Goal, weekly minutes, preferences as quoted data
    AG->>H: Turn 1
    H-->>AG: Call the tool get_plan_progress
    AG->>AG: Tool returns topics, statuses, prerequisites
    AG->>H: Turn 2 with the tool result
    H-->>AG: ActivityChoice: topic, reason, minutes
    AG-->>API: The proposal
    API->>API: Rule check
    alt Allowed: not done, prerequisites done, minutes fit the week
        API->>API: source = agent
    else Breaks a rule, or the agent failed or ran out of time
        API->>API: source = fallback, the next topic in plan order
    end
    API->>EV: Remember "Suggested X, N minutes, because ..."
    API-->>UI: 200 with topic, title, reason, minutes, source, memory_records_used
    UI-->>L: Suggestion card with reaction buttons
```

Limits: at most 3 model turns and 2 tool calls. A turn over the limit gives the fallback
`turn_limit`, and a tool call over the limit is cancelled.

### 1.3 `POST /plans/{plan_id}/next-activity/feedback`: the learner reacts

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant UI as Browser
    participant API as API
    participant DB as DynamoDB
    participant EV as Short-term events
    participant ST as USER_PREFERENCE strategy
    participant RC as Long-term records

    L->>UI: Type a note, click "Too hard"
    UI->>API: POST feedback: topic_id, reaction, note
    Note over API: Bad reaction or note over 280 characters: 422
    API->>DB: Read the plan
    Note over API: Not the owner, or topic not in the plan: 404
    API->>EV: Remember "My reaction to X: too hard. Note: ..."
    alt Memory stored it
        API-->>UI: 200 remembered = true
        UI-->>L: "Thanks, I'll remember that."
    else Memory unavailable
        API-->>UI: 200 remembered = false
        UI-->>L: "Thanks. That could not be saved right now."
    end
    Note over EV,RC: Later, inside AWS, no request involved
    ST->>EV: Read the conversation events
    ST->>RC: Write a preference record in /learners/learnerId/preferences
```

### 1.4 `DELETE /learner/memory`: forget what you know about me

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant UI as Browser
    participant API as API
    participant RC as Long-term records
    participant EV as Short-term events

    L->>UI: Click "Forget what you know about me"
    UI-->>L: Confirm? Plans and progress stay.
    L->>UI: Yes, forget
    UI->>API: DELETE /learner/memory
    API->>RC: ListMemoryRecords in the learner's namespace
    API->>RC: BatchDeleteMemoryRecords
    API->>EV: ListSessions for the learner, one session per plan
    loop Every session
        API->>EV: ListEvents
        API->>EV: DeleteEvent, one call per event
    end
    alt Everything deleted
        API-->>UI: 204
        UI-->>L: "Done: what the agent remembered about you is erased."
    else Something failed
        API-->>UI: 503
        UI-->>L: "Your memory could not be erased. Please try again."
    end
```

DynamoDB is not touched: plans and progress stay.

## 2. Features and how they behaved

- **The agent decides; the code checks.** The rules never ask the model anything. In the cloud
  run every choice was allowed. The offline tests send in a rule-breaking choice, which is
  replaced by the next topic in plan order and labelled as a fallback.
- **Short-term memory** is a list of conversational events per actor (learner) and session (plan),
  kept for 30 days. We write two kinds of event: what was suggested, and how the learner reacted.
- **Long-term memory** is not written by us. The USER_PREFERENCE strategy read the events and,
  about a minute later, produced one structured record: *"Prefers short hands-on labs of about
  30 minutes rather than theory-heavy content"*. The next suggestion used it and chose a
  30-minute session instead of 104 minutes.
- **Namespaces** keep learners apart. Every retrieval names the learner's own namespace, and
  another learner got 0 records.
- **Forgetting** is two operations: records are deleted by namespace, and events by
  session. After it, both lists in AWS were empty.
- **Failure semantics.** Recall has a 2 s limit and is optional. If Memory is down, suggestions
  still work, which the offline tests prove.

## 3. Walkthrough

1. AWS console → Bedrock AgentCore → **Memory** → `study_planner_learners`: the strategy
   `learner_preferences` (User preference), its namespace `/learners/{actorId}/preferences`, and
   events expiring after 30 days.
2. Langfuse trace `e60b1fe37386a53e090af9970c4978eb`: `memory.recall` (its record text) →
   two Haiku turns around `get_plan_progress` → `next_activity.rule_check` → `memory.remember`.
3. Trace `c5e4b1c9d5bc5ffa0c81d4743956905f`: how a forget walks records, sessions and events.
4. IAM → role `study-planner-app` → statement `LearnerMemoryDataOnly`: seven data-plane actions on
   one memory ARN, and no `CreateMemory` or `DeleteMemory`.

## 4. Measured

| Item | Result |
| --- | --- |
| Terraform apply | memory 2 s, strategy 2 min 27 s |
| Long-term extraction | 64 s from the reaction to a retrievable record |
| Suggestion latency (Haiku) | 2.3 to 2.6 s, 2 model turns |
| Cost per suggestion | about $0.0047: Haiku about 2,900 / 270 tokens ($0.0042) plus one retrieval ($0.0005) |
| Cloud journey | about $0.045, including two Haiku plans |
| Least privilege | 20/20 |
| Offline gates | 321 backend and 85 frontend tests at 100%, 11 browser tests |

## 5. What changes in production

- **The learner ID** should come from sign-in (Slice 8). Today anyone holding a learner ID can
  read that learner's suggestions and erase their memory.
- **Forgetting at scale** should become an asynchronous job, because events are deleted one
  call at a time.
- **Records the learner can see.** Show and let the learner correct their remembered
  preferences, not only erase them.
- **Monitoring:** watch extraction delay and failures, and the `memory.status` rate (Slice 6).

## 6. Check your understanding

1. Why does the rule check not use the model at all?
2. Which AgentCore concept keeps one learner's records out of another learner's prompt?
3. A reaction was stored, but the next suggestion still said `memory_records_used: 0`. Name two
   possible reasons.
4. Why does forget need `ListSessions`, and why is it safe to grant?
5. What would the Strands `AgentCoreMemorySessionManager` have stored that we chose not to store?

## 7. Hands-on exercise

Run `./scripts/run-app.sh --cloud`, open a plan, and ask for a suggestion. React *Too hard* with a
note about how you like to learn. Wait about a minute, then run:

```bash
aws bedrock-agentcore list-memory-records --region us-east-2 \
  --memory-id "$(terraform -chdir=infra/baseline output -raw learner_memory_id)" \
  --namespace "/learners/<your learnerId from localStorage>/preferences"
```

Ask again and compare the reason and the minutes. Then press **Forget what you know about me**
and run the command again.

## 8. What Slice 4c builds on

Plan revision will create a new immutable plan version. Progress is keyed by topic, so it carries
over. The next-activity agent and its memory then work on the latest version unchanged.
