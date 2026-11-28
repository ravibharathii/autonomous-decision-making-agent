# Slice 5d learning debrief: goal-shaped plans

`brief.md` shows where the data lives and moves. This section walks through each changed call,
as measured on 2026-11-22.

## 1. What was built

### 1.1 `POST /plans`: focus first, then the path

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant FP as Focus picker (the plan's model)
    participant BR as Bedrock
    participant PB as Path builder (code)
    participant EX as Explainer agent
    participant DB as DynamoDB

    L->>API: POST /plans {goal, model_id, ...}
    API->>FP: goal (untrusted), the subject's 9 topics with titles
    alt Model has native_structured_output (Haiku, Mistral, Kimi, DeepSeek, Qwen)
        FP->>BR: Converse with outputConfig.textFormat json_schema (enum of 9 IDs + whole_subject)
        BR-->>FP: {"focus_topic_id": "agentcore-identity", "reason": "..."} (constrained)
    else Nova 2 Lite, gpt-oss-120b
        FP->>BR: Strands structured output (FocusChoice tool) on the same model
        BR-->>FP: tool input, validated by Pydantic
    end
    FP->>API: code check: ID in the enum, reason 1 to 200 characters
    alt Timeout (15 s), error, max_tokens or a failed check
        API->>API: focus = whole_subject, source fallback, focus_timeout, focus_error or focus_invalid
    end
    API->>PB: focus
    PB-->>API: the focus and its prerequisites, transitively, in curriculum order
    API->>EX: the path's topics only (the Slice 3c and 5a loop)
    EX-->>API: explanations, citations, or a labelled baseline (for example turn_limit)
    API->>DB: version with topics (snapshot), focus, activities
    API-->>L: 201: Focus: AgentCore Identity · 6 of 9 topics in AWS Bedrock AgentCore
```

### 1.2 `POST /plans/{id}/revisions` with a new goal

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant FP as Focus picker
    participant RV as revise_plan (code)
    participant DB as DynamoDB

    L->>API: {expected_version: 1, goal: "Now add memory"}
    alt Goal unchanged (only minutes, weeks or reason)
        API->>RV: no new focus: the same topics and focus
    else Goal changed
        API->>FP: new goal
        FP-->>API: agentcore-memory
        API->>RV: new focus
        RV->>RV: path(memory) plus done topics, the rest dropped
        RV->>RV: what_changed.topics_added = [memory], topics_removed = [tools-and-mcp, gateway]
    end
    API->>DB: conditional transaction on latest_version (Slice 4c)
    API-->>L: 201 version 2: Added to your path, Removed from your path
```

### 1.3 `POST /plans/{id}/next-activity` and `POST /plans/{id}/study-logs`

These read the plan's own topics (prerequisites limited to the plan), so a learner on the Memory
path is offered AgentCore Memory after Bedrock Models, never Tools and MCP.

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant DB as DynamoDB
    participant R as Rules and drafts (code)
    participant AG as Chooser or drafter (the plan's model)

    L->>API: POST next-activity, or POST study-logs
    API->>DB: Get the latest version with progress
    DB-->>API: activities, progress, topics snapshot (or none)
    alt The version has a topics snapshot (created in 5d or later)
        API->>R: titles and prerequisites from the snapshot
    else A plan from before 5d
        API->>R: topics derived from today's curriculum (topics_of)
    end
    R->>R: keep only prerequisites that are in this plan's path
    alt Next activity
        R->>AG: eligible topics (not done, prerequisites done) as the progress tool
        AG-->>R: one topic, minutes and a reason
        alt The choice breaks a rule
            R-->>L: the first eligible topic, labelled fallback (rule_violation)
        else The choice is allowed
            R-->>L: the agent's choice, for example AgentCore Memory after Bedrock Models
        end
    else Study log draft
        R->>AG: topics done and next, by their snapshot titles (for example Tools and MCP)
        AG-->>L: the draft to approve (Slice 5b, unchanged)
    end
```

## 2. Features and how they behaved

- **Bedrock structured outputs (constrained decoding).**
  - **The request:** `outputConfig.textFormat` takes a JSON schema as a string. Every object
    needs `additionalProperties: false`. `maxLength` is not supported, so code checks the
    reason.
  - **The result:** 7 of 7 native picks returned a valid enum value, with no parsing or schema
    failures.
  - **Not supported:** Nova 2 Lite refuses the field outright. gpt-oss-120b accepts it but
    returns no JSON text.
- **Validate after generation (Strands structured output).** For the two other models, a
  Pydantic tool schema did the job. 4 of 4 picks were valid.
- **Constraint is not judgement.**
  - The enum stops invented topics.
  - It did not stop Haiku choosing Gateway for "Deploy my agent to production".
  - It also did not stop an inaccurate reason ("Gateway is the core routing component").
  - Evaluating focus quality is Slice 6's job.
- **The grammar compile cost.** The documented "up to about 90 s" for a new schema did not
  happen here: first calls took 0.8 to 4.4 s for a 4-property schema.
- **Snapshots.** Each version stores its topics, so the curriculum change in this very slice
  did not alter any older plan's rules. Older plans derive their topics on read.

## 3. Walkthrough

1. **Langfuse:** a `POST /plans` trace from the cloud check. `focus.pick` comes before
   `plan.explain`; open the `focus.pick` span for the method, topic, path size and reason.
2. **The raw request:** run `uv run python scripts/model_probe.py --native
   us.amazon.nova-2-lite-v1:0` to see the "doesn't support the outputConfig field" error.
3. **DynamoDB:** a version 2 item has `topics`, `focus` and `what_changed.topics_added`.
4. **The Knowledge Base:** the three new documents in the data source, and citations to them in
   the Memory and Identity plans.

## 4. Measured

| Item | Result |
| --- | --- |
| Focus picks in the cloud | 11 of 11 valid: 7 native, 4 Strands, 0 fallbacks |
| Plans | 9 of 11 agent plans; 2 hit `turn_limit` (9 topics on Haiku; gpt-oss once) |
| Cost per plan | $0.0024 (gpt-oss) to $0.0206 (Haiku, the 6-topic Identity path), focus tokens included |
| Ingestion | 3 documents indexed, 0 failed |
| Slice Bedrock spend | native probe under $0.01; cloud check about $0.11 |
| Offline gates | 623 backend and 140 frontend tests at 100%, 18 browser tests |

## 5. What changes in production

- **Evaluate the focus choice** against a labelled set of goals (Slice 6), and route to a
  stronger model if quality is low.
- **Let the learner override the focus,** with the picker's choice as the default.
- **Explainer limits that scale with the path length,** or explain long paths in batches.
- **Pre-compiled grammars:** for large or many schemas, warm them on deploy (the 24 h cache).

## 6. Check your understanding

1. What does an `enum` in a structured-output schema guarantee, and what does it not?
2. Why did Nova 2 Lite and gpt-oss-120b need a different path, and what is the trade-off?
3. Why does each plan version store its topics, instead of reading the curriculum?
4. A revision changes the goal from Gateway to Memory with Agent Fundamentals done. Which
   topics stay, which are added, and which are removed?
5. Why did the "learn everything" plan fall back, and which earlier slice's decision set that
   limit?

## 7. Hands-on exercise

Create "Deploy my agent to production" on Haiku and on Qwen3 235B, and compare the focus and
reason. Then revise the Haiku plan with the goal "Deploy my agent to AgentCore Runtime" and see
What changed.

## 8. What the next slice builds on

**5e, any subject:** a free-text subject. The same structured-output path generates a topic list
(3 to 8 topics with prerequisites), validated by code: unique IDs, known prerequisites, no
cycles. The per-version snapshot from 5d is where those generated topics live.
