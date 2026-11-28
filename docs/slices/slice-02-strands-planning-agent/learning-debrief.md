# Slice 2 learning debrief: Strands agent on Bedrock and Ollama

Written on 2026-11-15, after owner validation.

## 1. What was built

The same plan request now also gets, for every topic, a goal-specific explanation and suggested
minutes. A Strands agent writes the explanations and a 1–10 weight per topic; code turns weights
into minutes. The model provider is switchable: a free fake, a local Ollama model, or Amazon
Bedrock.

```text
FastAPI -> deterministic planner -> ordered topics
        -> Strands Agent (system prompt v2, no tools, structured output)
              -> BedrockModel (ConverseStream API)   or   OllamaModel (local)
        <- {topic_id, explanation, weight} per topic
        -> validation: schema, same topics in the same order
        -> minutes = allocate_minutes(weights, budget)      (code, not the model)
        -> success: agent plan  |  any failure: labelled baseline + fallback_reason
        -> DynamoDB transaction: plan + activities + generation metadata
```

## 2. Functionality mapped to technology

| What the learner sees | Technology |
| --- | --- |
| Explanation per topic | Strands `Agent` calling a model with a versioned system prompt (`prompts/plan_explainer_v2.md`) |
| Minutes per topic | Model returns weights; `allocate_minutes` turns them into whole minutes summing exactly to the budget |
| "Explained by bedrock · us.anthropic.claude-haiku-4-5-..." | `GenerationMetadata` saved with the plan: provider, model ID, prompt version, latency, tokens |
| "Baseline plan — agent unavailable" | Deterministic fallback with a machine-readable reason (`model_error`, `output_limit`, `timeout`, `schema_invalid`, `topics_mismatch`, `budget_too_small`) |
| Goal box stops at 500 characters | Pydantic `max_length=500` plus HTML `maxLength`; the goal is sent to the model as labelled untrusted data |

## 3. Amazon Bedrock concepts, as we met them

- **Foundation models and model access.** Bedrock hosts models from several providers behind one
  API. Your AWS account must be *entitled* to each model. That is why Opus 5.5 and Haiku 5.5 failed
  with `AccessDeniedException: ... is not available for this account` even though they were listed,
  and why Haiku 4.5 worked once you enabled it. Listing a model is not the same as being allowed to
  call it.
- **Inference profiles.** IDs like `us.anthropic.claude-haiku-4-5-20251001-v1:0` are cross-region
  inference profiles, not raw model IDs. The `us.` prefix lets Bedrock route a request to capacity
  in several US regions; `global.` routes worldwide. We found ours with
  `aws bedrock list-inference-profiles --region us-east-2`.
- **Converse / ConverseStream API.** One request and response format for every Bedrock chat model:
  messages, a system prompt, tool definitions, and `usage` (input and output tokens) in the
  response. Strands' `BedrockModel` uses `ConverseStream`, which is visible in the error messages we
  saw. Because the API is model-neutral, switching Claude versions is a configuration change.
- **Credentials and region.** `BedrockModel` uses the standard AWS credential chain (your
  `~/.aws` profile) and an explicit region (`BEDROCK_REGION`, default `us-east-2`). DynamoDB Local
  uses separate dummy credentials, so the two never mix.
- **Tokens, limits and cost.** You pay per input and output token. `max_tokens` caps output, which
  bounds cost and length. Measured: Haiku 4.5 took about 3 s per plan, about 1,250 input / 450
  output tokens, under half a cent; all Bedrock use in this slice cost under $0.03.

## 4. Strands Agents concepts

- **Agent = model + system prompt + tools + loop.** Our agent has no tools and makes one call, so it
  is not yet an agentic loop. That arrives in Slice 3 with a retrieval tool.
- **Model providers.** `BedrockModel` and `OllamaModel` implement the same interface, so the agent
  code is identical for cloud and local. Our `providers.py` picks one from `MODEL_PROVIDER`.
- **Structured output.** `agent(prompt, structured_output_model=PlanExplanation)` asks the model to
  answer in the shape of a Pydantic model. Strands validates the reply and raises
  `StructuredOutputException` if the model cannot produce it; we map that to `schema_invalid`.
- **`MaxTokensReachedException`.** Raised when the model hits `max_tokens` before finishing. With
  `qwen3.6`, a "thinking" model whose hidden reasoning counts toward the cap, this happened
  repeatedly, so we raised the cap to 4,096, gave it its own reason (`output_limit`), and switched
  the local default to `gemma4:latest`.
- **Usage metrics.** `result.metrics.accumulated_usage` gives input and output tokens, which we save
  per plan.
- **Cancellation.** Strands has no built-in wall-clock timeout, so our service runs the call in a
  worker thread and sets Strands' `cancel_signal` when time runs out.

## 5. Harness engineering lessons

- **Keep the model away from arithmetic.** Haiku 4.5 wrote fluent explanations but its minutes
  exceeded the budget. Moving the maths into code (prompt v1 to v2) made budget violations
  impossible. Let the model judge; let code calculate.
- **Validate everything the model returns.** Topic order is checked against the deterministic
  planner, so the model cannot add, drop or reorder topics.
- **Always have a fallback.** Every failure still gives the learner a usable plan, labelled.
- **Observability pays off immediately.** Logging the exception class (never its message) found the
  `MaxTokensReachedException` on the first try.
- **Prompts are versioned artifacts.** A behaviour change got a new version (`v2`), and every plan
  records which version produced it.
- **Fluent is not correct.** Local models invented facts (for example about Strands). Invariants
  protect structure, not truth. Grounding in approved course material is Slice 3's job.

## 6. Guided walkthrough in AWS

1. **Bedrock console, Model access** (us-east-2): see which models your account may call. Haiku 4.5
   is enabled; Opus 5.5 and Haiku 5.5 are not.
2. **Bedrock console, Cross-region inference:** find `us.anthropic.claude-haiku-4-5-...` and the
   regions it can route to.
3. **CLI:**
   ```bash
   aws bedrock list-inference-profiles --region us-east-2 \
     --query "inferenceProfileSummaries[?contains(inferenceProfileId,'haiku-4-5')]"
   ```
4. **Billing, Cost Explorer:** filter by service "Amazon Bedrock" to see this slice's cents.
5. **Not enabled yet:** Bedrock model invocation logging (full prompt and response capture). It
   stays off until Slice 6 decides where logs go and how long they are kept, since prompts contain
   learner goals.

## 7. What changes in production

```drawio width=800
<mxfile>
  <diagram id="vLvCqOSwtqAMELHK4w8s" name="Page-1">
    <mxGraphModel>
      <root>
        <mxCell id="0"/>
        <mxCell id="1" parent="0"/>
      </root>
    </mxGraphModel>
  </diagram>
</mxfile>
```

- The app calls Bedrock with your personal profile today. Production uses a least-privilege IAM
  role allowed to invoke only approved models (Slice 3 baseline, ADR 0002).
- Output-quality evaluation, Guardrails and invocation logging come in Slice 6.
- The agent runs on your laptop; AgentCore Runtime hosting comes in Slice 7.

## 8. Check your understanding

1. Why can a model appear in `list-inference-profiles` yet still return `AccessDeniedException`?
2. What does the `us.` prefix in an inference-profile ID do?
3. Why did moving from minutes to weights remove the `over_budget` failure entirely?
4. What is the difference between `schema_invalid` and `output_limit`, and which Strands exception
   causes each?
5. Our Slice 2 agent is not yet an agentic loop. What is missing?

## 9. Hands-on exercise

Run the same request against two providers and compare the saved metadata:

```bash
./scripts/run-slice-02.sh --local
# create a plan in the browser, then stop the app and run:
BEDROCK_MODEL_ID=us.anthropic.claude-haiku-4-5-20251001-v1:0 ./scripts/run-slice-02.sh --cloud
# create the same plan again
```

Use the DynamoDB `scan` command from the Slice 1 debrief to compare `latency_ms`,
`input_tokens`, `output_tokens` and the explanations. Which model was faster, and which explained
the topics more accurately?

## 10. What Slice 3 builds on

The agent gets its first tool, a read-only course-material search, so explanations cite approved
sources instead of the model's memory. That brings the Terraform baseline, an IAM role for Bedrock,
embeddings, and a pay-per-use vector store.
