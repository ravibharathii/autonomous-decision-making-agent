# Amazon Bedrock Converse API

Summary written for the Study Planner sample material. Read the official page for details.

The Converse API sends a conversation to a Bedrock model with one consistent request format across
model providers. A request contains messages with roles, an optional system prompt, inference
settings such as the maximum number of output tokens, and optional tool definitions. The response
contains the model's message, a stop reason and token usage.

When the model wants to use a tool, the stop reason is tool use: the application runs the tool and
sends the result back in the next message. Agent frameworks such as Strands run this loop for you.
