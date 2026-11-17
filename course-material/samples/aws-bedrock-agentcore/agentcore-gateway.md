# AgentCore Gateway

Summary written for the Study Planner sample material. Read the official page for details.

AgentCore Gateway turns existing APIs, Lambda functions and services into tools that agents can
call through the Model Context Protocol (MCP). The gateway handles the translation between MCP and
the target, and manages inbound and outbound authentication.

A useful learning order is: write a tool directly in the agent's code first, then move it behind a
gateway so several agents can share it, and finally restrict which tools each agent may call.
