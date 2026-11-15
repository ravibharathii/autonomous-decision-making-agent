# Slice 1 acceptance criteria

## AC-01: Create a valid plan

Given the configured AWS Bedrock AgentCore curriculum and a learner who supplies a non-empty goal, positive weekly study minutes, and positive target weeks, when the learner submits the form, then the system creates plan version 1 and displays its ordered activities.

## AC-02: Respect prerequisites

Every planned topic must appear only after all of its configured prerequisites. The system must reject a generated plan that violates this invariant.

## AC-03: Persist and retrieve the plan

After a plan is created, refreshing the plan page must retrieve the same plan identifier, version, inputs, activities, and status from DynamoDB.

## AC-04: Reject invalid constraints

When weekly study minutes or target weeks are zero, negative, missing, or not numeric, the system must not create a plan and must show a useful validation message.

## AC-05: Correlate one request across layers

Each create-plan request must have one correlation identifier returned to the frontend and included in backend structured logs without exposing secrets or personal data.

## AC-06: Discover configured subjects

Given the configured curricula, when the learner opens the form, then the subject control lists
exactly the subjects returned by `GET /subjects` (identifier and display name, in configuration
order) and the learner can choose any of them. If the subjects cannot be loaded, the form shows an
accessible error and cannot be submitted.

## AC-07: Plan a selected subject end to end

Given the learner selects Azure AI Foundry, when they submit valid constraints, then the system
creates plan version 1 from the Azure AI Foundry curriculum in prerequisite order, persists it in
DynamoDB, and after a refresh displays the same plan with its subject. No subject-specific rule is
added to the planner, API, or UI: a curriculum is configuration only.

Azure AI Foundry curriculum (owner-approved, 2026-11-15):

| Topic | Prerequisites |
| --- | --- |
| agent-fundamentals | — |
| foundry-projects | agent-fundamentals |
| azure-openai-models | foundry-projects |
| foundry-agent-service | foundry-projects |
| tools-and-connectors | foundry-agent-service |
| evaluation-and-tracing | azure-openai-models, foundry-agent-service |
