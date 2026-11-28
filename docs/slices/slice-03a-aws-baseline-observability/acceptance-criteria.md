# Slice 3a acceptance criteria (approved by the owner on 2026-11-15)

## AC-01: Terraform baseline from one command

Given AWS credentials for the owner's IAM user, when the owner runs `make cloud-up`, then Terraform
creates (state bootstrap on first run only) an S3 state backend with native locking, the on-demand
DynamoDB table `study-planner` in us-east-2, the IAM role `study-planner-app` assumable only by the
owner's IAM user, a $5 monthly AWS Budget alert to an email supplied at apply time, Transaction
Search with the `aws/spans` log group retained for 7 days, and every resource tagged
`project=study-planner` and `slice=3a`. Running it again changes nothing. `make cloud-down`
removes everything except the state bucket.

## AC-02: Infrastructure gates

`make infra-check` runs `terraform fmt -check`, `terraform validate`, `checkov` with no unexplained
failures, and the allow-list policy, which fails if the plan contains any resource type outside
the approved pay-per-use list. A test proves the policy rejects a banned resource such as
`aws_nat_gateway` or `aws_opensearchserverless_collection`.

## AC-03: Least-privilege role

Running under the `study-planner` profile (assumed role), the app creates a plan with Bedrock Claude
Haiku 4.5 and stores it in the AWS table. The same role is denied invoking a model that is not
approved, and denied access to any other DynamoDB table. Both denials are verified.

## AC-04: Data backend switch

`DATA_BACKEND=aws` makes the app use the AWS table through the standard AWS credential chain.
`DATA_BACKEND=local` (the default) uses DynamoDB Local. An unknown value stops the API at startup
with a clear message. Automated tests never call AWS.

## AC-05: One trace per plan request

Creating a plan produces one trace whose root span carries the correlation ID and contains spans
for the HTTP request (method, path, status, request and response body), the deterministic planner,
the agent run (provider, model, prompt version), each model call (input messages, output messages,
token usage), the validation decision (source, fallback reason), and the DynamoDB write. The trace
is visible in Langfuse locally and in CloudWatch / X-Ray.

## AC-06: Content and secret controls

With `TRACE_CONTENT=false`, no span contains prompts, model output, or request and response bodies.
With content on or off, no span contains credentials, AWS keys, session tokens, authorization
headers or Langfuse keys. Logs stay content-free (Slice 2 AC-06 still passes).

## AC-07: Telemetry never blocks the learner

With the collector stopped or unreachable, plan creation still succeeds with no learner-visible
error, and the API responds within its normal time.

## AC-08: Cost and resource evidence

The implementation evidence lists every AWS resource created, the actual Bedrock and span volumes of
a test session, the cost seen in Cost Explorer (or why it is not yet visible), and the reasoning for
idle cost staying under $1 per month.
