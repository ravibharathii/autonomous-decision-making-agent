# Slice 3a learning brief: AWS infrastructure baseline and end-to-end observability

- Date: 2026-11-15. Presented before acceptance criteria (AI_HANDOFF.md 4.1).
- Governing decisions: ADR 0002 (pay-per-use, per-slice IaC), ADR 0003 (tracing with content).
- The app keeps running locally; from this slice it uses real AWS resources.

## 1. What you will be able to do at the end

Create a plan in the local app and then, in the AWS console, see the whole request as one trace: the
API call, the Bedrock model call with its prompt, response and tokens, and the DynamoDB write. All
AWS resources come from Terraform, the app runs under a narrow IAM role instead of your personal
keys, and the build blocks anything that would cost money while idle.

```text
Browser -> local FastAPI + Strands --(OTLP)--> OpenTelemetry Collector (Docker)
                 |                                   |-> local trace viewer (Docker, free)
                 |  assumes role study-planner-app   |-> CloudWatch / X-Ray (SigV4, pay per use)
                 |-> Bedrock (Haiku 4.5 profile)
                 |-> DynamoDB table in us-east-2 (on demand)
Terraform: S3 state, IAM role and policy, DynamoDB table, AWS Budget, log retention, tags
```

## 2. Features and concepts

### Terraform (infrastructure as code)

- **Providers, resources, state.** The AWS provider turns `.tf` files into API calls. State records
  what exists so Terraform can compute changes.
- **Plan vs apply.** `terraform plan` shows exactly what will change; `apply` does it. Every change
  is reviewed as a plan first, which is also where cost and security checks run.
- **Remote state.** State lives in an S3 bucket with native locking (`use_lockfile = true`,
  Terraform 1.10+; you have 1.15.8), so no DynamoDB lock table is needed. The bucket itself is
  created once by a tiny bootstrap configuration with local state (the chicken-and-egg problem).
- **Tags.** Default tags `project=study-planner` and `slice=3a` on every resource make cost
  traceable in Cost Explorer.

### IAM for Bedrock: least privilege

- Today the app uses your IAM user's long-lived keys, which can do far more than it needs.
- 3a creates a role, `study-planner-app`, that your user may assume. Your local AWS profile
  `study-planner` switches to it automatically (`role_arn` + `source_profile`), giving the app
  short-lived credentials.
- Its policy allows only:
  - `bedrock:InvokeModel` and `bedrock:InvokeModelWithResponseStream` on the Haiku 4.5 inference
    profile in us-east-2 **and** on the foundation model in every region the profile routes to
    (us-east-1, us-east-2, us-west-2, read from `aws bedrock get-inference-profile`). Missing one
    destination region gives intermittent `AccessDeniedException`s, depending on where Bedrock
    routes;
  - read and write on the one DynamoDB table;
  - sending spans to X-Ray.
  Exact action names (for example for Converse and OTLP spans) are confirmed against the IAM
  service authorization reference while writing the policy.

### DynamoDB in AWS

- Same table design as DynamoDB Local: `PK`/`SK`, on-demand billing (pay per request), 7 days of
  nothing costs only storage pennies.
- The app needs one change: today it always passes dummy `local` credentials. In AWS mode it must
  use the standard credential chain (the assumed role). Tests keep using DynamoDB Local.

### OpenTelemetry

- **Trace:** one request end to end. **Span:** one step (API call, model call, DB write), with
  attributes, timing and a parent. **OTLP:** the standard wire protocol for sending them.
- **Instrumentation:** Strands already emits spans for the agent run and each model call, with
  `gen_ai.input.messages`, `gen_ai.output.messages` and `gen_ai.usage`. We add FastAPI
  instrumentation (API request and response) and botocore instrumentation (every AWS call).
- **Collector:** a container that receives OTLP from the app and forwards it to several
  destinations. The app sends to one place; the collector handles AWS signing and fan-out.
- **Content capture (ADR 0003):** full content in traces, `TRACE_CONTENT` switch, never secrets,
  logs stay content-free.

### CloudWatch, X-Ray and Transaction Search

- X-Ray stores and visualises traces; CloudWatch is where they are searched and correlated with
  logs. AgentCore Observability (Slice 7) is built on the same stack.
- **Transaction Search** must be turned on to accept spans at the OTLP endpoint
  `https://xray.us-east-2.amazonaws.com/v1/traces`. Spans then land in the log group `aws/spans`.
  It is an **account-wide** setting.
- Requests to that endpoint are signed with SigV4 (your AWS credentials). Some sources mention a
  newer bearer-token option; we use SigV4 through the collector's AWS auth extension.
- Limit to know: spans over about 200 KB are rejected, so very long prompts are truncated in traces.

### Cost controls (ADR 0002)

- **AWS Budget:** emails you above $5 actual monthly spend. The email address is a Terraform
  variable in a git-ignored file.
- **checkov:** static security scan of Terraform (for example public buckets, missing encryption).
- **Banned-resource policy:** our own check that fails the plan if it contains NAT gateways,
  OpenSearch Serverless, EC2, provisioned capacity, customer-managed KMS keys and similar.
- **infracost:** estimates monthly cost from the plan. Needs a free infracost account and API key
  (an external service; your decision).
- **Retention:** 7 days on `aws/spans` and app log groups.

## 3. Expected cost

Pricing below is from third-party summaries; it is re-checked on the AWS pricing pages before apply.

| Item | Pricing basis | Expected for this project |
| --- | --- | --- |
| S3 state bucket | Storage and requests | Well under $0.01/month |
| DynamoDB on demand | Per request and GB stored | Cents/month |
| IAM, Budgets (first two) | Free | $0 |
| Span ingestion (Transaction Search) | About $0.35 per GB ingested; 1% of spans indexed free | A plan trace is a few KB: fractions of a cent |
| CloudWatch log storage | Per GB-month, 7-day retention | Cents |
| Bedrock Haiku 4.5 | Per token | About $0.004 per plan (measured in Slice 2) |
| Local collector and trace viewer | Docker on your machine | $0 |

Idle cost: cents, within the $1 ceiling.

## 4. Alternatives considered

- **Keep personal keys:** simpler, but no least-privilege lesson and a much bigger blast radius.
- **App exports straight to X-Ray (ADOT Python SDK), no collector:** fewer containers, but the app
  would need AWS signing and separate wiring for the local viewer.
- **Local only:** $0, but no CloudWatch / X-Ray learning (rejected by owner).
- **Local viewer:** Jaeger (one container, general-purpose, shows prompts as raw attributes) vs
  Arize Phoenix (one container, built for LLM traces) vs Langfuse (best LLM UI, but several
  containers including databases).

## 5. Failure modes to expect

- `AccessDeniedException` from Bedrock if a destination region is missing from the policy.
- Spans accepted but not searchable if Transaction Search is off.
- Expired assumed-role credentials (one hour by default) in long sessions; the AWS SDK refreshes
  them through the profile.
- Terraform state lock left behind after an interrupted apply.
- Traces lost if the collector is down; the app must keep working (telemetry never blocks a plan).

## 6. What you will see in AWS

- **IAM > Roles > study-planner-app:** the trust policy (who may assume it) and the permissions.
- **CloudWatch > Application Signals / Transaction Search, and X-Ray traces:** one trace per plan,
  with the Bedrock span showing prompt, response and tokens.
- **DynamoDB > Tables > study-planner:** items written by the app.
- **Billing > Budgets:** the $5 budget. **Cost Explorer**, filtered by tag `project=study-planner`.

## 7. Official documentation to read

- Terraform S3 backend: https://developer.hashicorp.com/terraform/language/backend/s3
- Bedrock cross-region inference and IAM: https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles-support.html
- IAM roles and `AssumeRole`: https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles.html
- CloudWatch Transaction Search: https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch-Transaction-Search.html
- Exporting OTLP to CloudWatch: https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch-OTLP-UsingADOT.html
- Strands observability: https://strandsagents.com/latest/documentation/docs/user-guide/observability-evaluation/traces/

## 8. Decisions needed before acceptance criteria

1. Local trace viewer: Jaeger, Phoenix or Langfuse.
2. Cost estimation: infracost (free external account) or our own resource allow-list check only.
3. Turning on Transaction Search for the AWS account (account-wide setting).
4. Where the app stores data when you run it: DynamoDB Local or the AWS table.

## 9. Owner decisions (2026-11-15)

1. Local trace viewer: **Langfuse** (self-hosted in Docker Compose; heavier, best LLM trace UI).
2. Cost check: **our own allow-list** of pay-per-use resource types; no infracost account.
3. **Transaction Search enabled** for the AWS account.
4. Data: **switchable** with `DATA_BACKEND`. `--cloud` runs use the AWS table; `--fake`, `--local`
   and all automated tests use DynamoDB Local.
