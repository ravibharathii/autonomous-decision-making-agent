# AgentCore Runtime

Summary written for the Study Planner sample material. Read the official page for details.

AgentCore Runtime hosts agents and tools as managed, serverless endpoints. Each user session runs
in its own isolated environment, so one user's session data is separated from another's. Sessions
can last for long-running work, and you pay for the resources a session actually uses.

To deploy, you package the agent with a small entry point, deploy it to Runtime, and invoke it
through the AgentCore API. Runtime integrates with AgentCore Identity for authentication and with
AgentCore Observability, which records traces of each invocation.
