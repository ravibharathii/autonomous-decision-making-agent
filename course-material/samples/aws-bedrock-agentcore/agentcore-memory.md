# AgentCore Memory

Summary written for the Study Planner sample material. Read the official page for details.

AgentCore Memory gives agents short-term and long-term memory without running a database.
Short-term memory stores the events of a session (what the user and the agent said), grouped by
an actor and a session. Long-term memory is extracted from those events by memory strategies,
for example a user-preference strategy, and stored as records in namespaces that you choose, such
as one namespace per user.

An agent writes events as the conversation happens and retrieves the most relevant long-term
records before it answers, so it can remember a learner's preferences across sessions. Events
expire after a retention period you configure, and records can be deleted, which matters for
privacy.

A useful learning order is: record events for one session, add one built-in strategy, then
retrieve records by namespace and use them in a prompt.
