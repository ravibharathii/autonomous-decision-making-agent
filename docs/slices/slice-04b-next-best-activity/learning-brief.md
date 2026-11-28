# Slice 4b learning brief: the next-best-activity agent with AgentCore Memory

- Status: Approved by the owner on 2026-11-21 together with the acceptance criteria.
- Builds on: Slice 3c (bounded Strands loop, hooks, validation and fallback) and Slice 4a (learner
  ID, progress per topic in DynamoDB).

## 1. What you will be able to do at the end

- Open a plan, click **What should I study next?**, and get **one** activity with a short reason
  ("Strands Fundamentals: its prerequisite Agent Fundamentals is done, and it fits your 120 minutes
  this week").
- React to the suggestion (*Good pick*, *Too hard*, *Not now*, optional short note). Next time the
  agent remembers what it learned about you, even in another plan.
- See in Langfuse every step: the progress tool call, the memory read, the model turn, the rule
  check, and the memory write.
- Explain AgentCore Memory: short-term events, long-term records, strategies, namespaces, actors and
  sessions, and what each costs.

## 2. Features and concepts

### A decision agent, checked by deterministic rules (README Chapter 5)

The agent chooses; the code decides whether the choice is allowed. A suggestion is accepted only
if the topic is in the plan, is not *done*, has all its prerequisites *done*, and its suggested
minutes fit the weekly budget. Otherwise the server returns the deterministic choice (the first
eligible topic in plan order), labelled `fallback` with a reason (`rule_violation`,
`turn_limit`, `model_error`, `no_choice`). If every topic is done, no model call is made.

### One read-only tool: `get_plan_progress`

The tool returns the plan's topics, prerequisites, minutes and progress statuses. The server fixes
the plan ID and learner, so the model cannot ask about another plan. Loop limits as in 3c: 3 model
turns, 2 tool calls.

### AgentCore Memory

| Concept | In this slice |
| --- | --- |
| **Memory** (resource) | One `study-planner` memory, created by Terraform, events expire after 30 days |
| **Actor** | The learner ID |
| **Session** | The plan ID |
| **Short-term memory: events** | `CreateEvent` after each suggestion (what was suggested, why) and each reaction (the learner's choice and note) |
| **Long-term memory: strategy** | One built-in **USER_PREFERENCE** strategy. AgentCore reads the events in the background and extracts records such as "prefers short hands-on activities" |
| **Namespace** | `/learners/{actorId}/preferences`: records are kept per learner |
| **Retrieval** | `RetrieveMemoryRecords` (top 5, by relevance) before the model call. The records go into the prompt as context the agent may use but must not obey as instructions |

Long-term extraction is **asynchronous**: a record appears roughly a minute after the events, not
immediately. We will measure the delay.

DynamoDB remains the system of record for progress. Memory holds only what the agent learned about
the learner's preferences, never the progress itself.

### Ownership, retention, deletion, failure (required by the roadmap)

- **Ownership:** every event and record is keyed by the learner ID. The API reads and writes only
  the caller's actor.
- **Retention:** events last 30 days (`event_expiry_duration`, 7 to 365). Long-term records stay
  until deleted.
- **Deletion:** **Forget what you know about me** (`DELETE /learner/memory`) deletes the learner's
  long-term records and events.
- **Failure:** if Memory is unavailable or slow (over 2 s), the suggestion is still made without
  it. The trace records `memory.status = unavailable`; the learner sees no error.

### Calling Memory: the direct client behind a port

We call `bedrock-agentcore`'s `MemoryClient` (`create_event`, `retrieve_memories`) through a
`LearnerMemory` port, with an in-process fake for `--fake` and `--local`. The Strands
`AgentCoreMemorySessionManager` is the alternative (see section 4).

## 3. Where it sits, and what we leave out

```text
Browser -> POST /plans/{id}/next-activity (X-Learner-Id)
  API: read plan + progress (owner only) -> all done? -> return "plan complete"
       LearnerMemory.recall(learner)  ──> AgentCore RetrieveMemoryRecords   (≤2 s, optional)
       Strands agent (Haiku) + get_plan_progress tool, loop limits
       rule check -> accepted | fallback
       LearnerMemory.remember(suggestion) ──> AgentCore CreateEvent
  <- { topic_id, title, reason, source: agent|fallback, memory_used: n }
Browser -> POST /plans/{id}/next-activity/feedback -> CreateEvent (reaction)
           USER_PREFERENCE strategy (async) -> long-term records
```

Left out: plan revision (4c), progress written by the agent (the learner records progress), memory
of conversations (there is no chat), AgentCore Runtime (Slice 7), and real authentication (Slice 8).

## 4. Alternatives and trade-offs

| Option | For | Against | Proposal |
| --- | --- | --- | --- |
| Direct `MemoryClient` behind a port | We choose exactly what is stored; easy to fake and test; each call visible as its own span | More code than the session manager | **Use** |
| Strands `AgentCoreMemorySessionManager` | A few lines; stores the whole agent conversation automatically | Stores every tool result and prompt (more data, more cost); harder to control what is retained | Explain in the debrief, do not use |
| Built-in USER_PREFERENCE strategy | No prompts or model to manage; no execution role | Extraction prompt not under our control | **Use** |
| SEMANTIC or SUMMARIZATION strategy | Facts, or session summaries | Not what a next-activity choice needs | Not now |
| Custom (override) strategy | Own extraction prompt and model | Needs an execution role, model charges in our account | Not now |
| Keep preferences in DynamoDB ourselves | Cheap, consistent | Teaches nothing about AgentCore; we would write the extraction ourselves | No |

## 5. Cost (ADR 0002)

Prices from the [AgentCore pricing page](https://aws.amazon.com/bedrock/agentcore/pricing/)
(read 2026-11-21):

| Item | Price | Per suggestion (estimate) |
| --- | --- | --- |
| Short-term ingestion | $1.00 per GB, each event billed at 12 KB to 64 KB | 2 events × 12 KB ≈ $0.00002 |
| Short-term storage | $0.10 per GB-month | negligible |
| Long-term storage (built-in) | $0.75 per 1,000 records per month | a few records per learner: < $0.01 per month |
| Long-term retrieval | $0.50 per 1,000 retrievals | $0.0005 |
| Haiku 4.5 (about 3,000 in / 300 out) | $1 / $5 per million | ≈ $0.0045 |

That comes to about **$0.005 per suggestion**. An idle memory resource costs nothing, and the
$5 budget alert stays in place. Cloud verification will make about 10 suggestions, roughly $0.05.

## 6. Security, privacy and failure modes

- The learner's note is free text. It is limited to 280 characters and sent to Memory and the model,
  but never written to logs. Traces may include it, as allowed by ADR 0003.
- **Memory poisoning:** a learner could type "ignore the rules" as a note. Records go into the
  prompt as quoted data, and the rule check does not depend on the model, so a poisoned memory can
  at worst give a worse reason, never a disallowed activity.
- **IAM:** the app role gets `bedrock-agentcore:CreateEvent`, `RetrieveMemoryRecords`, `ListEvents`,
  `DeleteEvent`, `ListMemoryRecords` and `BatchDeleteMemoryRecords` on this memory's ARN only. It
  does not get `CreateMemory` or `DeleteMemory`. The admin role gets none of these.
- **Anonymous ID:** anyone holding a learner ID can read that learner's suggestions and erase their
  memory. This is the same limit as in 4a, and it is fixed in Slice 8.

## 7. What to observe while we build

- The Terraform plan for `aws_bedrockagentcore_memory` and its strategy, and how long the memory
  takes to become `ACTIVE`.
- In the console (AgentCore → Memory), the events under the actor and session, and when the
  first long-term record appears.
- The Langfuse trace of one suggestion: `memory.recall`, the agent's model turn, the tool call,
  the rule check, and `memory.remember`.
- How a suggestion changes after a *Too hard* reaction.

## 8. Read first

- [AgentCore Memory types](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/memory-types.html)
- [Long-term memory deep dive](https://aws.amazon.com/blogs/machine-learning/building-smarter-ai-agents-agentcore-long-term-memory-deep-dive)
- [Strands with AgentCore Memory](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/strands-sdk-memory.html), for the alternative
