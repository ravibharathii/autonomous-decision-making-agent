# Slice 3c learning brief: the first agentic loop

- Date: 2026-11-17 (reviewed after the Slice 3b debrief).
- Builds on Slice 2 (the Strands explainer, validation and labelled fallback) and Slice 3b (the
  retriever port, the course material and the Knowledge Base).

## 1. What you will be able to do at the end

When a learner creates a plan, the agent searches the subject's course material, may search again
if the first results are thin, and returns explanations that cite the passages it used. The plan
shows the sources. In the trace you see each loop turn: model call, tool call, retrieval, model call.

```text
Browser -> API -> planner (deterministic topics) -> Strands agent loop
                    |-- model turn 1: "call search_course_material(query)"
                    |-- tool -> retriever port (Knowledge Base or local; subject and limit fixed by server)
                    |-- model turn 2: maybe search again
                    |-- model turn n: final structured answer: weight, explanation, citations per topic
                    '-- our validation: topics, weights, every citation retrieved in this run
                         -> agent plan with sources, or labelled baseline with a reason
```

## 2. Features and concepts

### The agent loop (Strands event loop)

- Until now the agent made one model call with `tools=[]`. Now it gets one tool and Strands runs its
  **event loop**: call the model; if the model asks for a tool, run it and send the result back;
  repeat until the model stops asking for tools and gives its answer.
- Structured output in Strands is itself delivered as a tool call (`PlanExplanation`), so the final
  answer is one more model turn. The turn count includes it.
- This is the first time the model **chooses an action**: whether to search, what to search for, and
  whether to search again. Everything else stays deterministic: topics, order and minutes.

### Our tool, not a generic one

- `search_course_material(query)` is a `@tool` function built per request. It closes over the plan's
  subject and the result limit (5), so the model only chooses the query text. It cannot search
  another subject, change the Knowledge Base, or ask for more results.
- Strands' ready-made `retrieve` tool lets the model pass the Knowledge Base ID and filters, so we do
  not use it.
- Results go back to the model as a short list: `chunk_id`, title, version, score and text.

### Controls (Strands hooks)

- **Hooks** are callbacks Strands runs at points in the loop. We use two:
  - `BeforeModelCallEvent`: counts model turns; past the limit (4) the run stops with `turn_limit`.
  - `BeforeToolCallEvent`: counts searches; past the limit (3) the search is cancelled with a message
    ("search limit reached, answer now") instead of running. The model can still answer.
- The existing controls stay: the 60-second wall-clock timeout (measured against several turns), the output-token
  cap per model call, and the weights-to-minutes rule.
- **Citation validation** after the loop: every cited `chunk_id` must be one the tool returned in this
  run. An invented one rejects the whole answer (`citation_invalid`). Citations are optional per
  topic, because not every topic will have material.

### Prompt injection

- Retrieved text is data, not instructions. The prompt says so, the tool result is wrapped as data,
  and the outcome is protected by code, not by the prompt: the tool set is fixed, the subject is
  fixed, and the validator rejects anything outside the contract.
- Only approved, admin-uploaded documents are ingested (Slice 3b), which reduces but does not remove
  the risk.

### The fake and local providers

- `--fake`: a scripted explainer that calls the real tool once with the goal and cites the top result.
  No model, no cost, deterministic for browser tests.
- `--local`: Gemma 4 through Ollama with the same tool, searching the local TF-IDF index. Small models
  call tools less reliably; their failures show up as labelled fallbacks, which is useful to see.

## 3. Expected cost

| Item | Pricing basis | Expected |
| --- | --- | --- |
| Haiku 4.5 per plan (cloud) | Per token, 2–4 turns, each resending the conversation with retrieved text | About $0.01–0.02 per plan (Slice 2: about $0.003) |
| Retrieve per search | Query embedding (a few Titan tokens) and one S3 Vectors query | Fractions of a cent |
| Automated tests, `--fake`, `--local` | No AWS calls | $0 |

Measuring this needs a few real plans in cloud mode, which I will ask you to approve.

## 4. Alternatives considered

- **Strands' generic `retrieve` tool:** less code, but the model controls the Knowledge Base ID and
  filters.
- **Retrieve once before the model call (plain RAG, no loop):** cheaper and predictable, but no
  agentic decision to learn. The debrief compares the two.
- **Bedrock Agents (managed agent with an action group):** AWS runs the loop; less control over
  limits and tracing in our code. AgentCore Runtime hosting comes in a later slice.

## 5. Failure modes to expect

| Failure | What happens |
| --- | --- |
| The model keeps searching | Searches past 3 are cancelled; past 4 turns: `turn_limit` fallback |
| The model cites a chunk it did not retrieve | `citation_invalid` fallback |
| The Knowledge Base call fails | The tool reports an error to the model once; the run falls back with `retrieval_error` |
| The subject has no material | The tool returns nothing; explanations are labelled uncited |
| A document contains instructions | No effect on tools, subject or validation (test document) |
| Gemma 4 locally calls tools badly | Labelled fallback, visible in the trace |

## 6. Official documentation to read

- Strands agent loop: https://strandsagents.com/latest/documentation/docs/user-guide/concepts/agents/agent-loop/
- Strands Python tools: https://strandsagents.com/latest/documentation/docs/user-guide/concepts/tools/python-tools/
- Strands hooks: https://strandsagents.com/latest/documentation/docs/user-guide/concepts/agents/hooks/
- Bedrock tool use (Converse): https://docs.aws.amazon.com/bedrock/latest/userguide/tool-use.html
