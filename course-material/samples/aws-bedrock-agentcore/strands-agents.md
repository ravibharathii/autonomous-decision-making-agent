# Strands Agents

Summary written for the Study Planner sample material. Read the official page for details.

Strands Agents is an open-source Python SDK for building agents. An agent combines a model, a
system prompt and tools. Strands runs the agent loop: it calls the model, executes the tools the
model asks for, returns the results to the model and repeats until the model gives a final answer.

Strands supports Amazon Bedrock and other model providers, structured output, and OpenTelemetry
traces for every model call and tool call.
