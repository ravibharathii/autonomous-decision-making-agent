# ADR 0002: Pay-per-use cloud infrastructure, provisioned per slice

- Status: Accepted (2026-11-15)
- Decision owner: Project owner
- Scope: All AWS resources from Slice 3 onward

## Context

The project is a learning and portfolio system used in short sessions. The owner wants AWS cost to
occur only when something runs. The original roadmap deferred all Terraform to Slice 7, which would
leave cost, least privilege and budgets uncontrolled until late and create a large, untested
infrastructure step at the end.

## Decision

1. **Infrastructure as code per slice.** Slice 3 starts with a small Terraform baseline: remote
   state in S3 with native locking, an AWS Budget alert, cost-allocation tags, a least-privilege
   role allowed to invoke only the approved Bedrock models, and the DynamoDB table. Every later
   slice adds the Terraform for the resources it introduces. Slice 7 narrows to AgentCore runtime
   deployment and environment separation.
2. **Pay-per-use services only.** Allowed by default: Bedrock invocation, DynamoDB on-demand, S3,
   Lambda, API Gateway (HTTP), AgentCore Runtime (consumption billing, to be confirmed against
   current pricing before use), and free-tier CloudWatch.
3. **Banned unless a new ADR approves them:** NAT Gateway, OpenSearch Serverless, EC2, always-on or
   provisioned databases, DynamoDB provisioned capacity, customer-managed KMS keys, and paid
   alarms or dashboards beyond the free tier. Vector search must use a pay-per-use option (for
   example S3 Vectors) or stay local; this is decided in Slice 3.
4. **Infrastructure stays deployed between sessions** with near-zero idle cost (storage only).
   `make cloud-down` destroys everything except Terraform state on demand.
5. **Enforced in the build:**
   - `terraform fmt`, `terraform validate` and a security scan (`checkov`) on every change;
   - a policy check that fails the plan if a banned resource type appears;
   - `infracost` estimate of the idle monthly cost, which fails above **$1 per month**;
   - every resource tagged `project=study-planner` and `slice=<id>`;
   - log retention of 7 days; test data in an isolated table emptied after tests.
6. **Spend alert:** an AWS Budget emails the owner when actual monthly spend passes **$5**. The
   email address is a Terraform variable supplied at apply time and is never committed.

## Consequences

### Benefits

- Idle cost stays in the cents, mostly within the free tier.
- Cost, least privilege and drift are visible from the first cloud resource, not only in Slice 7.
- Each slice's infrastructure is reviewed and tested together with the feature that needs it.

### Costs and risks

- Slice 3 grows by the baseline work.
- Some managed defaults are excluded, notably OpenSearch Serverless for Bedrock Knowledge Bases,
  so retrieval needs a pay-per-use alternative.
- Cost estimates cover idle cost; actual spend depends on usage and is caught by the budget alert,
  not the build.
- Storage is never literally free. True $0 idle requires `make cloud-down`, which deletes cloud
  data.

## Review triggers

Revisit if a required capability has no pay-per-use option, if idle cost exceeds the ceiling, or
when moving from a learning deployment to a production one.
