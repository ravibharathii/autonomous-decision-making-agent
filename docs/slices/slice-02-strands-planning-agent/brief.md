# Slice 2: Local Strands planning agent with switchable model provider

- Status: Validated by the owner on 2026-11-15. AC-07 is proven for Ollama (`gemma4:latest`) and
  Bedrock (Claude Haiku 4.5).
- Depends on: Slice 1 (validated by the owner on 2026-11-15, commit `72446f3`).

## User outcome

As a learner, I submit the same request as in Slice 1 and receive a plan whose activities each come
with a goal-specific explanation and a suggested time allocation, produced by a Strands agent. If
the agent cannot produce a valid result, I still get the deterministic baseline plan, clearly
labelled.

As the owner, I can switch the agent between a local model (Ollama) and a cloud model (Amazon
Bedrock) with one configuration value and no code change.

## Owner decisions (2026-11-15)

| Decision | Choice |
| --- | --- |
| Model provider | Both, switchable: `MODEL_PROVIDER=ollama` (local) or `MODEL_PROVIDER=bedrock` (cloud) |
| Agent role | Explain and time-box only. Topic selection and order stay deterministic |
| Failure behavior | Save and return the Slice 1 baseline plan, labelled, with the failure reason recorded |
| Test strategy | Deterministic fake model for unit, contract and default browser tests; separate opt-in browser test against a real provider |

## End-to-end flow

1. The learner submits subject, goal and time constraints, as in Slice 1.
2. The deterministic planner produces the ordered baseline activities (unchanged).
3. The planning agent receives the curriculum topics, the ordered activities, the time budget and
   the learner goal (as delimited, untrusted data), and returns structured output: one explanation
   and suggested minutes per activity.
4. Deterministic validation checks the schema, that the topics match the baseline exactly in
   order, and that the total minutes fit within the time budget.
5. Valid output becomes an agent plan. Any failure becomes a labelled baseline plan.
6. The plan and its generation metadata are persisted atomically in DynamoDB.
7. The UI shows explanations, minutes, and which provider and model produced the plan. A refresh
   shows the same plan.

## Implementation boundary

- `strands-agents` in the backend, behind a `PlanExplainer` port: `StrandsPlanExplainer`
  (Bedrock or Ollama model) and a deterministic `FakePlanExplainer`.
- Provider selection from environment: `MODEL_PROVIDER` (`ollama` | `bedrock` | `fake`),
  `OLLAMA_MODEL`, `OLLAMA_HOST`, `BEDROCK_MODEL_ID`, `AWS_REGION`. An invalid configuration fails
  at startup with a clear message.
- A versioned prompt artifact (`prompts/plan_explainer_v1.md`) holding role, objective,
  constraints, output schema and refusal behavior.
- Bounded execution: a single agent call with no tools, a timeout, and an output-token cap.
- `run-slice-02.sh` takes `--local` / `--cloud` (default `fake`), so switching is one flag.

## Proposed defaults (owner may change)

- Ollama model: `gemma4:latest` (owner choice on 2026-11-15, replacing `qwen3.6:35b-a3b`, which
  repeatedly hit its output limit). Override with `OLLAMA_MODEL`.
- Bedrock model: Claude Opus 5.5 by default. Claude Haiku 5.5 is the low-cost alternative. The
  exact Bedrock model or inference-profile ID will be confirmed against the account (read-only
  `aws bedrock list-inference-profiles`) before the first real call, and set via
  `BEDROCK_MODEL_ID`.

## Explicitly excluded

- The agent choosing, skipping or reordering topics
- Tools, MCP, memory, RAG, chat, or plan revision
- AgentCore Runtime or any deployed AWS resource (Bedrock is called from the local backend only)
- Authentication, Terraform, hosting
- Evaluation datasets and release thresholds (Slice 6)

## Risks and controls

| Risk | Control |
| --- | --- |
| Prompt injection through the learner goal | Goal is length-limited, delimited as data, and the output is schema-validated. The agent has no tools and no side effects |
| Invalid or hallucinated topics | The topic list must equal the baseline exactly, otherwise fall back |
| Over-budget allocation | Deterministic sum check, otherwise fall back |
| Cost overrun (Bedrock) | Output-token cap, one call per plan, opt-in real-provider tests, cost recorded in evidence |
| Latency and hangs | Timeout, then fall back. Latency recorded per plan |
| Leaking learner data in logs | Logs carry only IDs, provider, model, latency, tokens and the fallback reason code |
| Unsafe rendering of model text | Explanations rendered as plain text, never HTML |
