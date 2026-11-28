# AgentCore Observability

Summary written for the Study Planner sample material. Read the official page for details.

AgentCore Observability shows what an agent did: each request, model call, tool call and
retrieval as OpenTelemetry traces and spans, with metrics such as latency, token usage and errors.
Traces are delivered to Amazon CloudWatch, where Transaction Search and dashboards let you follow
one request end to end and compare runs.

Agents instrumented with OpenTelemetry, such as Strands agents, emit these spans automatically;
your own code can add spans for the steps that matter, such as validation and fallbacks.

A useful learning order is: trace one request locally, send traces to CloudWatch, then add the
spans and metrics you need to explain cost, latency and failures.
