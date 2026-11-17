# Amazon Bedrock AgentCore: overview

Summary written for the Study Planner sample material. Read the official page for details.

Amazon Bedrock AgentCore is a set of managed services for running AI agents in production. It
works with agents built in any framework, such as Strands Agents, and with any model. The main
services are Runtime (hosting agents), Gateway (turning APIs and Lambda functions into tools for
agents), Memory (short-term and long-term memory), Identity (agent and user credentials),
Observability (traces and metrics) and built-in tools such as a code interpreter and a browser.

Learners usually start by building an agent locally, then deploy it to AgentCore Runtime, then add
tools through Gateway and memory, and finally monitor it with AgentCore Observability.
