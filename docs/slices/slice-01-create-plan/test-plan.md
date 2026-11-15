# Slice 1 test-first plan

## TDD sequence

For each behavior, write the test, run it, and record the expected failure before adding the minimum production implementation. Refactor only while the complete suite remains green.

## Test layers

### Browser acceptance tests

- A learner completes the form and sees the persisted plan.
- A page refresh displays the same persisted plan.
- Invalid time constraints display validation feedback and create no plan.

### API contract tests

- The create endpoint accepts the documented request and returns the documented plan representation.
- The retrieve endpoint returns the created plan.
- Validation errors use the documented error representation.
- The response includes a correlation identifier.

### DynamoDB integration tests

- Creating a plan uses a transactional write to persist its metadata, version, and ordered activities atomically.
- A conditional write prevents an existing plan version from being overwritten.
- A failed transaction leaves no partial plan items.
- A query reconstructs the same ordered domain representation.
- Tests run against DynamoDB Local without contacting an AWS account.

### Domain unit tests

- Topics are ordered after their prerequisites.
- Invalid curriculum dependencies are rejected.
- Invalid learner constraints are rejected.
- The first plan receives version 1 and active status.

### Frontend component tests

- Form values produce the documented API request.
- Successful responses render the ordered activities and explanation.
- Validation and server failures render accessible feedback.
- Loading and retry states behave predictably.

## Coverage gate

All handwritten executable Python and TypeScript code must reach 100% for statements, branches, functions, and lines. Generated files, declarative configuration, and third-party code are excluded only through explicit documented configuration.

## Quality beyond coverage

- Mutation testing for prerequisite and validation logic.
- Schema and migration verification.
- Formatting, linting, and type checking.
- No secrets in source or logs.
- One clean-checkout execution test.
