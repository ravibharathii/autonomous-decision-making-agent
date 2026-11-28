# Slice 3c learning debrief: the first agentic loop

## 1. What was built

```text
POST /plans -> planner (topics, order, budget: deterministic)
            -> Strands Agent(tools=[search_course_material], hooks=[LoopLimits])
                 turn 1  chat: model asks for 1..n searches (Haiku: 3 in parallel)
                         BeforeToolCallEvent: reserve a search slot or cancel (limit 3)
                         search_course_material(query) -> CourseSearch (subject, limit 5 fixed)
                                                       -> Retrieve (KB) or TF-IDF (local)
                 turn 2+ chat: more searches, or the answer through the PlanExplanation tool
                         BeforeModelCallEvent: more than 4 turns -> turn_limit
            -> validation: topics, weights, every citation in this run's retrieved chunks
            -> agent plan with sources, or the labelled baseline with a reason
```

## 2. Features and how they behaved

- **The event loop.** Strands alternates model calls and tool runs until the model answers. The
  structured answer is itself a tool (`PlanExplanation`), so it is the last turn.
- **Our tool.** A `@tool` function created per request that closes over the plan's search. The model
  sees one parameter, `query`. When a model passed `subject_id` and `limit` anyway, Strands dropped
  them: the function never receives arguments it does not declare.
- **Hooks.** `BeforeModelCallEvent` counts turns and stops the loop; `BeforeToolCallEvent` can
  cancel one tool call with a message the model reads as an error result. Strands runs one turn's
  tool calls concurrently, so the hook reserves a slot before any search runs.
- **Citations.** The model returns chunk IDs; code turns them into title, version and official URL
  from what the search returned. An ID that was never returned rejects the answer.
- **Models differ.** Haiku planned three searches up front and ran them in parallel (2–3 turns, about
  7 s). Gemma 4 searched one at a time, took 40 s for a good plan, and once searched until the turn
  limit stopped it.

## 3. Walkthrough

1. `/admin`: seed or upload material; run a test search.
2. `/`: create a plan; each activity shows its sources as links.
3. Langfuse (localhost:3001), trace `83240dee03df94b694afc4c6988f602e`: two `chat` spans with three
   `search_course_material` → `retrieval.search` → `Bedrock Agent Runtime.Retrieve` between them,
   then `PlanExplanation` and `plan.validate` (`agent.searches`, `agent.model_turns`,
   `plan.cited_chunk_ids`).
4. CloudWatch Transaction Search: the same trace ID.

## 4. Measured

| Item | Result |
| --- | --- |
| Haiku plans, cloud | 4 of 4 cited agent plans, 3 searches, 2–3 turns, 6.5–7.6 s |
| Cost per plan | About $0.0136 (Slice 2: $0.0034), mostly input tokens |
| Gemma 4, local | 1 cited plan (40 s), 1 `turn_limit` fallback |
| Prompt injection (Haiku) | Subject, weights and citations unaffected; poisoned passage cited for its true content |
| Offline gates | 206 backend, 50 frontend tests at 100%, 7 browser tests |

## 5. What changes in production

- Evaluate citation quality, not only validity (Slice 6): a valid chunk ID can still be a poor
  source.
- Reduce input tokens: shorter passages, or prompt caching of the system prompt and tool results.
- Bedrock Guardrails on retrieved text (Slice 6) in addition to admin approval of documents.

## 6. Check your understanding

1. Why can the model not search the Azure material when planning an AWS subject?
2. Why did four parallel searches all pass the first version of the search-limit hook?
3. Why is the structured answer counted as a model turn?
4. Why does a cited chunk ID have to be one returned in this run, not just one that exists in the
   Knowledge Base?
5. Why does a plan cost about four times Slice 2's when the output is about twice as long?

## 7. Hands-on exercise

Set `MAX_SEARCHES = 1` locally, run the backend tests, read which test fails and why, then create
a plan with `--local` and compare the trace with one made at 3. Restore the value afterwards.

## 8. What Slice 4 builds on

The loop, hooks and validated tool results become the base for memory: the agent will read the
learner's recorded progress through a tool in the same bounded way.
