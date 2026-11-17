# Observability in Azure AI Foundry

Summary written for the Study Planner sample material. Read the official page for details.

Foundry supports evaluating and monitoring generative AI applications. Evaluations measure quality
and safety, for example groundedness and relevance, on test data before release. Tracing records
each step of an agent run, including model calls and tool calls, using OpenTelemetry, so problems
can be found after deployment.

Evaluation and tracing are usually added once an agent works end to end, then used continuously.
