# Slice 1: Create and retrieve a basic study plan

## User outcome

As the initial learner, I can submit a learning goal and time constraints through a minimal web interface, receive a deterministic study plan based on the configured AWS Bedrock AgentCore curriculum, and retrieve the same persisted plan after refreshing the page.

## Why this slice exists

This slice establishes a fully working, non-LLM baseline across the browser, API, planning domain, and DynamoDB. Later slices will introduce probabilistic agent behavior and compare it against this known-correct baseline.

## End-to-end flow

1. The learner opens the local web application.
2. The learner selects a configured subject (AWS Bedrock AgentCore or Azure AI Foundry).
3. The learner enters a goal, weekly study minutes, and target duration.
4. The frontend submits a structured request to the Python API.
5. The deterministic planner selects and orders topics while respecting prerequisites.
6. DynamoDB stores the request, plan, version, and activities atomically.
7. The API returns the persisted plan.
8. The frontend displays the plan and its explanation.
9. Refreshing the page retrieves and displays the same plan.

## Proposed implementation boundary

- Next.js frontend with one plan-creation screen.
- Python API with one create-plan endpoint and one retrieve-plan endpoint.
- Deterministic planning domain with no model or agent dependency.
- DynamoDB Local for development and tests, using the same data-access contract intended for AWS DynamoDB.
- Two small curriculum fixtures (AWS Bedrock AgentCore and Azure AI Foundry), listed through
  `GET /subjects` so the UI never hard-codes subjects.
- Automated unit, integration, contract, and browser acceptance tests.
- Structured logs with a correlation identifier.

## Scope change (owner decision, 2026-11-15)

The original single-subject form showed a disabled dropdown that looked broken. The owner chose to
make subject selection real by adding a second fully working curriculum (Option B) instead of a
read-only field. See AC-06 and AC-07.

## Explicitly excluded

- Amazon Bedrock model invocation
- Strands
- AgentCore Runtime or Memory
- Chat
- Knowledge Bases
- MCP tools
- Authentication
- AWS infrastructure
- Plan revision

## Definition of done

- All acceptance criteria pass through the user interface.
- All handwritten executable Python and TypeScript code has 100% statement, branch, function, and line coverage.
- DynamoDB persistence and atomic writes are verified by integration tests.
- At least one validation failure is demonstrated through the UI.
- The application can be started locally from a clean checkout using documented commands.
- Test, coverage, trace, limitation, and retrospective evidence is recorded.
- The learner validates the working demonstration before the slice is released.
