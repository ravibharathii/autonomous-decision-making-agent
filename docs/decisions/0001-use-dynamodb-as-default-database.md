# ADR 0001: Use DynamoDB as the default application database

- Status: Accepted
- Decision owner: Project owner
- Scope: Study Planning Agent and its planned vertical slices

## Context

The project is intended to provide hands-on experience with AWS Bedrock and AgentCore while remaining small enough to understand and operate. Its initial access patterns are centered on a learner, plan, plan version, ordered activities, progress, assessments, approvals, and agent execution records.

The project owner selected DynamoDB as the default authoritative application database. This is a deliberate learning and architecture decision rather than a claim that DynamoDB is universally preferable to a relational database.

## Decision

Use DynamoDB as the default system of record for application data. Development and integration tests will use DynamoDB Local where practical. AWS environments will use managed DynamoDB tables provisioned through Terraform.

Introducing a SQL database later requires a separate ADR that identifies the access patterns DynamoDB cannot satisfy acceptably and compares migration, operational, cost, and consistency consequences.

## Modeling rules

- Define access patterns before defining keys or secondary indexes.
- Keep domain models independent from DynamoDB attribute and key formats.
- Access DynamoDB through repository interfaces rather than directly from UI, agent, or domain code.
- Use conditional writes for invariants and optimistic concurrency.
- Use transactional writes only when atomicity across multiple items is required.
- Store authoritative plans, versions, progress, assessments, and approvals in DynamoDB.
- Do not use AgentCore Memory as the authoritative source for these records.
- Add a secondary index only for a demonstrated query requirement.
- Test serialization, transactions, conditions, pagination, and failure behavior.

## Initial Slice 1 access patterns

1. Create one plan with version 1 and its ordered activities atomically.
2. Retrieve a complete plan by plan identifier.
3. Prevent an existing plan version from being overwritten.

The initial physical key design will be selected only after the API contract and tests make these access patterns executable.

## Consequences

### Benefits

- Direct experience with a core serverless AWS database.
- No database server, connection pool, or schema migration service to operate in AWS.
- Conditional and transactional operations can protect the initial plan invariants.
- On-demand capacity can support a small portfolio workload with minimal administration.

### Costs and risks

- Relationships and ad hoc reporting require deliberate access-pattern design.
- Poor partition-key choices are expensive to correct later.
- Additional query requirements may require new indexes or duplicated projections.
- Referential integrity must be enforced by domain logic and tested explicitly.
- Local emulation does not replace integration tests against AWS before release.

## Review triggers

Revisit this decision if reporting, cross-entity transactions, curriculum graph traversal, or unanticipated query patterns become materially complex, costly, or unreliable in DynamoDB.
