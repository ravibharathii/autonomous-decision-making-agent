# Slice 3c learning brief: the first agentic loop

- Date: 2026-11-16 (draft; reviewed again before 3c starts, after the 3b debrief).
- Builds on Slice 3b: the retriever port, the course material and the Knowledge Base.

## 1. What you will be able to do at the end

When a learner creates a plan, the agent searches the subject's course material, may search again
if the first results are thin, and returns explanations that cite the documents it used. The plan
shows the sources. In the trace you see each loop turn: model call, tool call, retrieval, model call.

```text
Browser -> API -> Strands agent loop (max N turns)
                    |-- model: "call search_course_material(query)"
                    |-- tool -> retriever port (Knowledge Base or local; subject fixed by server)
                    |-- model: answer with weights + citations
                    '-- validation: cited chunks must be among those retrieved in this run
```

## 2. Features and concepts

### The agentic loop (Strands)

- Until now the agent made one model call. Now it gets one tool, `search_course_material(query)`,
  and Strands runs the **event loop**: model, tool, model, until the model gives its final
  structured answer.
- The tool is ours, not Strands' generic `retrieve` tool, so that the subject filter is fixed by the
  server (the model cannot search another subject), results are trimmed, and spans are clear.
- **Controls:** a turn limit, the existing wall-clock timeout and output-token cap, a per-plan
  retrieval limit, exactly one allow-listed tool, and validation that every citation refers to a
  chunk actually retrieved in this run. Any failure gives the labelled baseline plan, with new
  fallback reasons (for example `turn_limit`, `citation_invalid`).
- **Prompt injection:** retrieved text is data, not instructions. The prompt says so, and the
  validator ignores anything the model was "told" by a document. Only approved, admin-supplied
  sources are ingested.

## 3. Expected cost

| Item | Pricing basis | Expected |
| --- | --- | --- |
| Haiku 4.5 per plan | Per token; 2–4 model turns with retrieved text | About $0.01–0.02 per plan (measured) |
| Retrieve queries | S3 Vectors queries and query embeddings | Fractions of a cent |

## 4. Alternatives considered

- **Strands' generic `retrieve` tool:** less code, but the model controls the Knowledge Base ID and
  filters.
- **Retrieve once before the model call (plain RAG, no loop):** cheaper and predictable, but no
  agentic decision to learn; kept as the comparison point in the debrief.

## 5. Failure modes to expect

- The model loops (searches repeatedly) until the turn limit: labelled fallback.
- The model cites a chunk it did not retrieve: `citation_invalid` fallback.
- Gemma 4 locally may call tools less reliably than Haiku 4.5.
- Retrieved documents containing instructions (prompt injection).

## 6. Official documentation to read

- Strands agent loop: https://strandsagents.com/latest/documentation/docs/user-guide/concepts/agents/agent-loop/
