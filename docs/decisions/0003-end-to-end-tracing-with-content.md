# ADR 0003: End-to-end OpenTelemetry tracing with full content, from Slice 3

- Status: Accepted (2026-11-15)
- Decision owner: Project owner
- Scope: Backend API, agent, model calls, tool calls and AWS SDK calls from Slice 3 onward

## Context

From Slice 3 the agent runs a loop: several model calls and tool calls per request. Debugging and
learning need to see every input and output in that flow. Slice 2 deliberately kept prompts, model
output and the learner goal out of logs (Slice 2 AC-06). Observability was planned for Slice 6.

Strands Agents 1.65 already emits OpenTelemetry spans for agent runs, model invocations and tool
calls, including `gen_ai.input.messages`, `gen_ai.output.messages` and `gen_ai.usage`, and can export
them over OTLP.

## Decision

1. **Tracing starts in Slice 3**, not Slice 6. One trace per request covers:
   - the API request and response (method, path, status, body, latency, correlation ID);
   - the deterministic planner and validation and fallback decisions;
   - the agent run (prompt version, provider, model);
   - every model call (input messages, output messages, stop reason, tokens, latency);
   - every tool call (name, arguments, result, latency);
   - every AWS SDK call (Bedrock, DynamoDB, S3) through botocore instrumentation.
2. **Full content in traces.** Prompts, model outputs, tool arguments and results, and API bodies
   are captured. A `TRACE_CONTENT` setting (default on) turns content capture off without a code
   change.
3. **Logs stay content-free.** Slice 2 AC-06 still holds for logs: correlation ID and metadata only.
   Traces, not logs, carry content.
4. **Never captured, even with content on:** credentials, AWS keys, tokens, authorization headers.
   A redaction step and a test enforce this.
5. **Two destinations through OTLP:**
   - locally, a free trace viewer in Docker Compose for everyday development (chosen in the Slice 3
     learning brief, for example Jaeger, Langfuse or Phoenix);
   - in AWS, CloudWatch / X-Ray (the stack AgentCore Observability uses), pay per use.
6. **Retention and cost (ADR 0002):** 7-day retention in AWS, no always-on paid dashboards or extra
   alarms, and pricing confirmed in the Slice 3 learning brief.
7. Slice 6 keeps evaluation, Guardrails, alerts, dashboards and cost attribution, building on these
   traces.

## Consequences

### Benefits

- Every model, tool and API step is visible, which suits learning and debugging the agent loop.
- One correlation ID links the UI, logs and traces.
- Vendor-neutral OpenTelemetry works the same locally and in AWS.

### Costs and risks

- Traces contain learner goals and model output, which is personal data. Mitigations: 7-day
  retention, access limited to the owner's account, `TRACE_CONTENT` off switch, and no secrets.
  Real multi-user use must revisit this (redaction or consent) before Slice 8.
- CloudWatch span and log ingestion is a small per-use cost.
- Slice 3 grows by the instrumentation work.

## Review triggers

Revisit before any real learner other than the owner uses the system, if trace cost exceeds the
ADR 0002 limits, or if AgentCore Observability changes the recommended setup.
