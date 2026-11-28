# AgentCore Identity

Summary written for the Study Planner sample material. Read the official page for details.

AgentCore Identity manages who may call an agent (inbound) and which credentials an agent uses to
call other services (outbound). Outbound credentials live in a token vault behind credential
providers: an API-key provider holds a static key, and an OAuth2 provider obtains tokens for the
agent itself or on behalf of a user who consents.

AgentCore Gateway can use these providers so that a tool call to an external API carries the right
credential, while the agent's code never sees the secret. Access to each provider is controlled
with IAM, through the caller's workload identity.

A useful learning order is: store one API key in a credential provider, use it from a gateway
target, then move to OAuth2 when users must consent.
