# Slice 5d learning brief: goal-shaped plans

- **Status:** approved by the owner on 2026-11-22, with the defaults D1 to D8.

- **Owner decision, 2026-11-22:** make the goal shape the plan.
  - **Why:** the owner saw that "Learning AgentCore Gateway" still produced the same five
    topics.
  - **What changes:** each plan stores its own topics; the agent picks the curated topic that
    best matches the goal; code builds the path, which is that topic plus its prerequisites in
    order.
- **Builds on:**
  - Slice 5c: model choice. The focus picker runs on the plan's model;
  - Slice 1: the deterministic planner;
  - Slice 3c: citations;
  - Slice 4: next activity and revisions;
  - Slice 4c: immutable versions.

## 1. What you will be able to do at the end

- **Get a plan shaped by your goal.**
  - "Learn AgentCore Gateway" gives Agent Fundamentals → Strands → Bedrock Models → Tools and
    MCP → **AgentCore Gateway**.
  - "Add memory to my agent" gives a shorter, different path ending in **AgentCore Memory**.
  - The plan shows **Focus: AgentCore Gateway**, with a one-line reason.
- **Trust that the model cannot pick a topic that does not exist.** The focus is chosen with
  **Bedrock structured outputs**: the response is *constrained* to a JSON schema whose
  `focus_topic_id` is an `enum` of the subject's topic IDs. Code still checks it.
- **Explain a per-plan topic snapshot.**
  - Each plan version stores the topics it was built from: id, title and prerequisites.
  - Next activity, revisions and the UI read the plan's own topics, not today's curriculum.
  - So changing the curriculum later never changes an existing plan.
- **Explain curated versus generated content.**
  - In 5d the topics are still **curated** (by the admin in code); only the *choice* is the
    model's.
  - 5e adds generated topics.

## 2. Features and concepts

### Bedrock structured outputs (new in this slice)

Until now, structured answers came through **Strands' structured-output tool**:
1. The model is offered a tool shaped like the answer.
2. Strands validates the arguments with Pydantic.
3. A bad answer is a `schema` fallback, after the tokens are spent.

**Structured outputs** move the check into the model server, through **constrained decoding**.
- Bedrock compiles your JSON schema into a grammar.
- While generating, the model can only produce tokens that keep the output valid.
- The output always parses, and an `enum` value is always one of the listed values.

Checked on the AWS docs, 2026-11-22:
- **Converse shape:**

  ```json
  "outputConfig": {"textFormat": {"type": "json_schema", "structure": {"jsonSchema": {
      "schema": "<the JSON schema as a string>", "name": "focus_choice",
      "description": "The curated topic that best matches the learner's goal"}}}}
  ```

- **Models:** Claude Haiku 4.5 supports it, through the US inference profile we already use.
- **Supported schema features:** `type`, `enum`, `const`, `required`, `pattern`, internal
  `$ref`.
- **Not supported:** `minLength`, `maxLength`, `minimum` and `maximum`.
- **Required:** every object must set `additionalProperties: false`, or Bedrock returns `400`.
- **First use is slow:** a new schema takes **up to about 90 s** to compile, then the grammar is
  cached for **24 hours** per account and schema. AWS advises a client read timeout of at least
  120 s.
- **Still possible:**
  - output cut off at `maxTokens` gives incomplete JSON;
  - structured outputs cannot be combined with Anthropic citations.
- **A sibling feature:** `strict: true` on a tool definition constrains *tool inputs* the same
  way. We compare it in the debrief.

What it does **not** do: decide *well*. The enum stops invented topics, not poor choices. So:
- a `reason` is required and shown to the learner;
- code still validates the answer (defence in depth);
- any failure falls back to the whole subject, labelled, which is exactly today's behaviour.

### Not every catalog model supports it (probe, 2026-11-22)

`scripts/model_probe.py --native` sent the focus schema to the 7 models from Slice 5c:

| Model | Native structured output | First call |
| --- | --- | --- |
| Claude Haiku 4.5 | yes | 1.4 s |
| Mistral Large 3 | yes | 4.4 s |
| Kimi K2.5 | yes | 2.6 s |
| DeepSeek v3.2 | yes | 3.4 s |
| Qwen3 235B | yes | 0.8 s |
| Nova 2 Lite | **no**: "This model doesn't support the outputConfig field" | — |
| gpt-oss-120b | **no**: it accepted the field but returned no JSON text | — |

All five that support it chose `agentcore-gateway` for "learn AgentCore Gateway".

The documented "up to 90 s" grammar compile did not appear for this small schema: every first
call took under 5 s.

So the catalog gains a flag, `native_structured_output`. For the two models without it, the
picker uses **Strands structured output on the same model** *(D8)*: all 7 passed that check in
5c. The plan records which method was used, so you can compare constrained decoding with
validate-after-generation on the same goal.

### Why call Converse directly for this one choice

Strands' Bedrock model does not pass `outputConfig`. The focus picker is a **small boto3
`converse` adapter**:
- one call;
- no tools;
- a server-built schema per subject.

That lets you see the raw Converse request and response. The explainer agent stays on Strands.

### The path is built by code

The model picks one topic, or `whole_subject`. **Code** builds the path:
1. take that topic;
2. add all its prerequisites, transitively;
3. put them in the curriculum's prerequisite order (the Slice 1 topological sort).

The model never orders topics or drops prerequisites.

### A curriculum that can branch

Today the AWS curriculum is a **single chain**, so any focus gives a prefix of the same five
topics. 5d gives it branches *(D1)*. The first five topics keep their prerequisites, so plans
created before this slice are unchanged:

```text
agent-fundamentals
└─ strands-fundamentals
   └─ bedrock-models
      ├─ tools-and-mcp
      │  ├─ agentcore-runtime
      │  │  └─ agentcore-observability   (new)
      │  └─ agentcore-gateway            (new)
      │     └─ agentcore-identity        (new)
      └─ agentcore-memory                (new)
```

| Goal (example) | Focus | Path |
| --- | --- | --- |
| Learn AgentCore Gateway | `agentcore-gateway` | 5 topics |
| Secure my agent's API keys | `agentcore-identity` | 6 topics |
| Remember user preferences | `agentcore-memory` | 4 topics |
| Deploy my agent | `agentcore-runtime` | 5 topics |
| Learn everything | `whole_subject` | 9 topics |

The Azure curriculum already branches. It is unchanged, and gets the same focus choice.

Topics gain a display **title**, for example "Tools and MCP" instead of "Tools And Mcp".

### Per-plan topic snapshots (DynamoDB)

- **Where they are stored:** each version's item stores `topics` (id, title, prerequisites)
  and `focus` (topic, reason, source, fallback reason).
- **Why:** the plan becomes self-describing. This is the usual "copy what you depend on into the
  record" pattern, the same reason citations are copied.
- **Plans from before 5d:** they have no snapshot, so their topics are derived from the
  curriculum on read, which gives the same five topics. Focus is "none (created before goal
  shaping)". No migration is needed.

### Revisions and next activity

- **Next activity** reads prerequisites from the plan's topics.
- **A revision that changes the goal** asks for a new focus. Done topics stay in the plan as
  frozen *(D3)*, the new path is added, and topics that are not done and are off the new path
  are dropped.
- **A revision that only changes minutes or weeks** keeps the focus and topics.
- **What changed** lists added and removed topics.

## 3. Data flow

```mermaid
flowchart LR
    subgraph Browser
        UI["Plan page: Focus and reason, path of N of M topics"]
    end

    subgraph API["FastAPI on your machine"]
        EP["POST /plans, POST /plans/{id}/revisions"]
        PICK["Focus picker: boto3 converse with outputConfig json_schema"]
        PATH["Path builder: focus + prerequisites, in order (code)"]
        EXP["Plan explainer agent (Strands, unchanged)"]
        NA["Next activity: reads plan.topics"]
    end

    subgraph AWS
        HAIKU["Bedrock: Claude Haiku 4.5, constrained decoding"]
        GW["AgentCore Gateway: course search, What's New"]
        DDB[("DynamoDB: version with topics and focus")]
    end

    UI -->|"1. goal, subject, time"| EP
    EP -->|"2. goal, curated topics"| PICK
    PICK <-->|"3. Converse, schema enum = topic ids"| HAIKU
    PICK -->|"4. focus_topic_id, reason"| PATH
    PATH -->|"5. ordered path"| EXP
    EXP <-->|"6. turns and tools, as in 5a"| GW
    EXP -->|"7. explanations, minutes, citations"| EP
    EP -->|"8. store topics, focus, activities"| DDB
    EP -->|"9. plan with focus"| UI
    NA -->|"10. prerequisites from the stored topics"| DDB
```

| Learner action | API call | What changes in 5d |
| --- | --- | --- |
| Creates a plan | `POST /plans` | A focus is picked first; activities are the path, not every topic; the response has `topics` and `focus` |
| Opens a plan or a version | `GET /plans/{id}`, `GET …/versions/{n}` | Returns the stored `topics` and `focus` (derived for older plans) |
| Revises with a new goal | `POST /plans/{id}/revisions` | Re-picks the focus; What changed lists added and removed topics |
| Asks what to study next | `POST /plans/{id}/next-activity` | Prerequisites come from the plan's topics |

## 4. API flow (draft)

### 4.1 `POST /plans`

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant FP as Focus picker
    participant H as Haiku (Converse)
    participant PB as Path builder
    participant EX as Explainer agent
    participant DB as DynamoDB

    L->>API: POST /plans {subject, goal, minutes, weeks}
    API->>FP: goal (untrusted), curated topics with titles
    alt The plan's model supports native structured output
        FP->>H: converse, outputConfig json_schema (enum of topic ids + whole_subject)
    else Nova 2 Lite or gpt-oss-120b (D8)
        FP->>H: Strands structured output on the same model, the enum checked in code
    end
    alt First use of this schema today
        Note over H: grammar compiled, documented up to ~90 s, measured under 5 s (D4)
    end
    alt Valid answer within the timeout
        H-->>FP: {"focus_topic_id": "agentcore-gateway", "reason": "..."}
        FP->>FP: Code check: known id, reason 1-200 characters
    else Timeout, error, max_tokens or an unexpected answer
        FP-->>API: whole_subject, focus_fallback reason
    end
    API->>PB: focus
    PB-->>API: path: focus + prerequisites, prerequisite order
    API->>EX: path topics (Slice 3c/5a loop, unchanged)
    EX-->>API: explanations, weights, citations, updates
    API->>DB: version with topics, focus and activities (one transaction)
    API-->>L: 201 plan with focus and path
```

### 4.2 `POST /plans/{id}/revisions` with a new goal

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant FP as Focus picker
    participant PB as Path builder
    participant DB as DynamoDB

    L->>API: revision {expected_version, goal: "Now add memory"}
    API->>FP: new goal
    FP-->>API: focus agentcore-memory, reason
    API->>PB: new path, plus the done topics (frozen)
    PB-->>API: topics kept, added and removed
    Note over API: minutes and weeks only: the focus and topics are kept
    API->>DB: conditional transaction on latest_version, as in 4c
    API-->>L: 201 version n+1, What changed lists topics added and removed
```

## 5. Where it sits, and what we leave out

Left out of 5d:
- **generated topics and free-text subjects:** that is 5e;
- **the learner choosing the focus themselves:** possible later, an easy addition *(D5)*;
- **more than one focus topic per plan;**
- **moving the explainer agent onto structured outputs:** it keeps its Strands loop, and
  citations need it;
- **Guardrails on the goal text:** Slice 6.

## 6. Alternatives and trade-offs

| Option | For | Against | Proposal |
| --- | --- | --- | --- |
| Bedrock structured outputs, `enum` of topic ids | Invalid topics cannot be generated; teaches constrained decoding; one call, about 60 output tokens | Grammar compiles on first use (up to 90 s); not passed through by Strands, so a small boto3 adapter | **Use** *(D2)* |
| Strands structured-output tool (as today) | No new code path | Validation only after generation; invalid ids still cost a fallback | Explain |
| `strict: true` tool use | Same constraint for tool inputs | We need an answer, not a tool call | Explain in the debrief |
| Embedding similarity (Knowledge Base Retrieve of the goal) | No generation | Matches words, not intent; needs topic documents for every topic | Mention |
| Keyword match in code | $0, deterministic | Brittle | **Use for `--fake` and `--local`** *(D6)* |

## 7. Cost (ADR 0002)

| Item | Estimate |
| --- | --- |
| Focus pick: about 700 input and 60 output tokens of Haiku | about $0.001 per plan |
| Revisions with a new goal | one more pick, about $0.001 |
| Shorter paths | fewer topics explained, so a slightly cheaper plan |
| New infrastructure | none. Structured outputs need no new IAM beyond `bedrock:InvokeModel`, to confirm in the spike |

The cloud check is about 5 plans across the goals in the table, about $0.08.

## 8. Security, privacy and failure modes

- **The goal is untrusted text.** It goes to the model as data. The enum means a prompt
  injection cannot produce a topic outside the curriculum, and the reason is shown as plain
  text.
- **Failures:**
  - **timeout (D4), throttling, `max_tokens`, schema errors (`400`):** the whole subject is
    used, labelled with `focus_timeout`, `focus_error` or `focus_invalid`. The plan is still
    created;
  - **the first-use compile delay:** a picker timeout of 15 s that falls back rather than
    blocking the plan. No warm-up is needed, because measured first calls took under 5 s.
- **Traces:** `focus.pick` carries the model, tokens, latency, chosen topic and fallback reason;
  `path.build` carries the topic count. The goal and reason appear only in traces, as content
  (ADR 0003).

## 9. What to observe while we build

- The raw Converse request in a trace: `outputConfig.textFormat` and the schema with its
  `enum`.
- First-call latency versus cached latency in Langfuse, which shows the grammar cache.
- DynamoDB: a new version item with `topics` and `focus`.
- The same goal in `--fake` and `--cloud`: keyword match versus the model's choice.

## 10. Read first

- [Get validated JSON results from models (structured outputs)](https://docs.aws.amazon.com/bedrock/latest/userguide/structured-output.html)
- [OutputConfig (Converse API reference)](https://docs.aws.amazon.com/bedrock/latest/APIReference/API_runtime_OutputConfig.html)
- [Claude Haiku 4.5 model card on Bedrock](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-anthropic-claude-haiku-4-5.html)
- [Structured outputs on Amazon Bedrock (AWS blog)](https://aws.amazon.com/blogs/machine-learning/structured-outputs-on-amazon-bedrock-schema-compliant-ai-responses)

## 11. Decisions for the owner

| # | Question | Proposed default |
| --- | --- | --- |
| D1 | Branch the AWS curriculum? | Yes: add `agentcore-memory`, `agentcore-gateway`, `agentcore-identity` and `agentcore-observability`, keeping the first five unchanged. Add three short curated course documents (Memory, Identity, Observability) for citations, for you to review |
| D2 | How is the focus picked in the cloud? | Bedrock structured outputs (boto3 `converse`, `enum` schema), checked by code |
| D3 | Done topics when a revision changes the goal | Kept, as frozen; not-done topics off the new path are dropped |
| D4 | First-use compile delay | No warm-up (measured under 5 s); picker timeout 15 s, then whole subject |
| D5 | Can the learner override the focus? | Not in 5d |
| D6 | `--fake` and `--local` | A deterministic keyword match on topic titles (no Ollama structured output) |
| D7 | `whole_subject` option | Yes: in the enum, for broad goals |
| D8 | Models without native structured output (Nova 2 Lite, gpt-oss-120b) | The same model through Strands structured output, labelled `focus_method: strands` (otherwise `native`) |
