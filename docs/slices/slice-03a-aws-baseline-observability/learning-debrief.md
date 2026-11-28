# Slice 3a learning debrief: Terraform, least privilege and end-to-end tracing

## 1. What was built

Your local app now uses real AWS resources created by Terraform, runs under a narrow IAM role, and
every request is one trace you can open in Langfuse and in CloudWatch.

```text
Browser -> local API --OTLP--> Collector --> Langfuse (localhost:3001)
             |  assumed role              \-> X-Ray OTLP endpoint (SigV4) -> CloudWatch aws/spans
             |-> Bedrock Haiku 4.5
             |-> DynamoDB study-planner (us-east-2)
Terraform: S3 state, IAM role, DynamoDB, Transaction Search, $5 budget
```

## 2. Features and how they behaved

- **Terraform plan/apply.** The plan listed exactly 9 resources and our policy checked that real
  plan. The second plan said "No changes": Terraform compares state with reality, which is what
  makes it repeatable.
- **Remote state with native locking.** State sits in S3; `use_lockfile` stops two applies at once.
- **A real-world surprise.** AWS refused to create `aws/spans`: the `aws/` prefix is reserved and
  X-Ray creates it (with 30-day retention). Not everything can be managed by Terraform; we set the
  retention afterwards with a script.
- **IAM least privilege.** The app's role can call one model profile and its three regions, one
  table, and send spans. Sonnet 4.6, another table and listing tables were all denied. The error
  named `bedrock:InvokeModel`, so a Converse call is authorized under that action.
- **Temporary credentials.** `aws sts assume-role` gave one-hour credentials to the API and the
  collector; your personal keys never reached the app.
- **OpenTelemetry.** Spans from FastAPI, our code, Strands and botocore all joined one trace,
  but only after passing the trace context into the agent's worker thread.
- **Structured output is a tool.** The trace shows the model "calling" `PlanExplanation`; its
  arguments are the model's answer.
- **Transaction Search.** Enabling it took about 6 minutes. With 1% indexing, the spans were in
  `aws/spans` but `batch-get-traces` returned nothing: Transaction Search is the way to find them.
- **Telemetry is non-blocking.** With the collector stopped, a plan still took under 3 seconds.

## 3. Walkthrough in AWS (us-east-2)

1. **IAM > Roles > study-planner-app:** "Trust relationships" (only your user) and the inline policy.
2. **CloudWatch > Application Signals > Transaction Search:** search for trace ID
   `1207915e895961976586bc5b8bfc0675`, then open the `chat` span to see prompt, output and tokens.
3. **CloudWatch > Log groups > aws/spans:** retention 7 days; each line is one span as JSON.
4. **DynamoDB > Tables > study-planner > Explore items:** the plan written by the app.
5. **Billing > Budgets:** `study-planner-monthly`. **Cost Explorer:** filter tag `project=study-planner`.
6. **Langfuse:** http://localhost:3001, login `owner@study-planner.local`, password in
   `.env.observability`.

## 4. Measured

| Item | Result |
| --- | --- |
| Bedrock Haiku 4.5 plan | 2.7 s, 1,217 in / 392 out tokens, about $0.003 |
| Trace size | 14 spans, about 28 KB |
| Secrets in stored spans | 0 matches |
| Plan with collector down | 201 in 2.9 s |
| Idle cost | Cents per month (storage only) |

## 5. What changes in production

- The app would run in AWS with its role attached directly, not assumed from a laptop (Slice 7).
- Learner content in traces would need consent or redaction for real users (ADR 0003).
- Alerts and dashboards on these traces come in Slice 6.

## 6. Check your understanding

1. Why does the IAM policy list the foundation model in three regions, not just us-east-2?
2. What does `terraform plan` saying "No changes" prove?
3. Why did Strands' spans need `contextvars.copy_context()` to join the request trace?
4. Why is `aws/spans` not managed by Terraform, and how is its retention controlled?
5. Why does the app keep working when the collector is down?

## 7. Hands-on exercise

Run `./scripts/verify-least-privilege.sh`, then edit the inline policy in the IAM console to remove
`us-west-2` from the model ARNs, create a few cloud plans, and watch for occasional
`AccessDeniedException`s in the fallback reason. Then run `make cloud-plan`: Terraform will show the
drift and `make cloud-apply` will restore it.

## 8. What Slice 3b builds on

The retrieval tool, embeddings and vector store will appear as new spans in these traces from the
first run, and their AWS resources go through the same Terraform, policy and cost checks.
