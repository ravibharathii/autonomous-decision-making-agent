# Slice 3b implementation evidence

- Date: 2026-11-16
- Branch: `slice-03a-aws-baseline-observability` (continuing after the Slice 3a commit `4e2ad44`)
- Acceptance criteria approved by the owner on 2026-11-16. Slice validated by the owner on 2026-11-17.
- New tools: Terraform resources `aws_s3vectors_*` and `aws_bedrockagent_*` (provider 6.73.0),
  pypdf 7.1.0, python-multipart.

## TDD cycles

| Cycle | Scope | Red observed | Green |
| --- | --- | --- | --- |
| 1 | Allow-list: S3 Vectors, Knowledge Base, data source; KB must be VECTOR on S3_VECTORS (AC-01) | 5 failures | 15 policy tests |
| 2 | Course material rules, versions, ingestion and search service (AC-03/04/05) | `ModuleNotFoundError: course_material` | 28 tests |
| 3 | Local document store, ingestion and TF-IDF search (AC-05) | `ModuleNotFoundError: local_course_material` | 10 tests |
| 4 | S3, Knowledge Base ingestion and Retrieve adapters with botocore `Stubber` (AC-04/05) | `ModuleNotFoundError: aws_course_material` | 5 tests |
| 5 | DynamoDB source registry, contract run against the double and DynamoDB Local (AC-04) | **Not observed**: code written with the tests | 7 tests |
| 6 | Admin API: token, uploads, versions, ingestion, search, traces (AC-03/06) | `ImportError: AdminConfigurationError` | 23 tests |
| 7 | Settings: local vs AWS, admin vs app credentials (AC-02/05) | Not observed separately (written with cycle 6) | 6 tests |
| 8 | Admin page (AC-03/05) | `Failed to resolve import "@/app/admin/page"` | 20 page tests |
| — | Admin API client | **Not observed**: code written with the tests | 7 tests |

## Final offline verification

`./scripts/verify-slice-03b.sh` exit 0 on 2026-11-17, after the owner-validation fixes (no AWS calls or cost): checkov 59 passed, 0 failed,
13 skipped with reasons; backend ruff, strict mypy, 179 tests, 1,075/1,075 statements and 186/186
branches; frontend lint, typecheck, 0 npm vulnerabilities, 49 tests at 100% on all four measures,
production build; Chromium 6 passed (including the admin journey: wrong token refused, upload,
ingestion, search, token absent from browser storage), 1 skipped (opt-in real model); Langfuse
received the browser journey's trace.

## AWS deployment (owner-approved)

- `make cloud-plan`: 14 to add, 1 to change (the app policy gains `bedrock:Retrieve`), 0 to destroy;
  pay-per-use policy passed.
- `make cloud-apply`: 14 added, 1 changed. The lifecycle rule took 1 min 6 s; the Knowledge Base 10 s.
- Re-run of `make cloud-plan`: **No changes** (AC-01).

## Acceptance criteria evidence

- **AC-01:** as above. Allow-list tests reject OpenSearch Serverless storage and the managed
  Knowledge Base type.
- **AC-02:** `./scripts/verify-least-privilege.sh`, 13 of 13 passed. App role: table allowed;
  Sonnet 4.6, another table and listing tables denied; Retrieve on our Knowledge Base allowed, on
  another denied; `s3:PutObject` and `bedrock:StartIngestionJob` denied. Admin role: listing
  ingestion jobs allowed; `bedrock:InvokeModel`, Retrieve (ours and another) and the plan table
  denied. Unit test: admin adapters use only the admin session, search only the default (app) one.
- **AC-03:** contract tests (401 without, with a wrong, or with a non-bearer token, and nothing
  stored; 503 when disabled; short token stops startup; six invalid-upload cases with 400 and
  nothing stored) and the browser journey.
- **AC-04:** registry contract tests on DynamoDB Local; a new version keeps the old record; the same
  version twice is a 409; the registry is written only after the store succeeds. In AWS: 8 sources
  registered, ingestion job `BE6JTUGQEZ` recorded STARTING then COMPLETE (8 scanned, 8 indexed,
  0 failed, 9 s).
- **AC-05:** cloud test search "isolated session for each user": AWS subject returned AgentCore
  Runtime (0.619), Gateway (0.533), Converse (0.519); Azure subject returned only Azure sources.
  Chunk IDs come from the Knowledge Base. Local adapter covered by unit and browser tests.
- **AC-06:** Langfuse traces for every admin action: `S3.PutObject`, `DynamoDB.PutItem/Query`,
  `Bedrock Agent.StartIngestionJob`, `Bedrock Agent.GetIngestionJob`,
  `Bedrock Agent Runtime.Retrieve`; the search span carries the query, chunk IDs and scores. Search
  trace `ada0edc0ad2bf4ec651db666b86c32ab` has 5 span records in CloudWatch `aws/spans`. Secret scan
  of 113 KB of stored spans: 0 matches for the admin token, AWS keys, Langfuse keys or bearer values.
  The query is removed when `TRACE_CONTENT=false` (contract test).
- **AC-07:** the 8 samples are 774 words (about 1,000 tokens) and became 8 vectors (one chunk each,
  under 300 tokens). At about $0.02 per million tokens the ingestion cost about $0.00002; each search
  embeds a few tokens and is one S3 Vectors query. The CloudWatch `InputTokenCount` metric for
  Titan returned no data for the Knowledge Base's own calls, so this is an estimate. Index size is
  about 33 KB of vectors plus metadata: idle cost is well under a cent per month.

## Defects found and resolved

1. **Second tracer in tests.** Importing `tests.conftest` as a module created a second provider that
   the `spans` fixture did not see. Tests now get the provider from a fixture.
2. **Same-second uploads tied.** Two versions registered in the same second could swap "current".
   Timestamps now have milliseconds.
3. **Search query not treated as content.** `retrieval.query` is now dropped with content capture
   off.
4. **Run script read Terraform state with the app role** (403), then **assumed the admin role with
   the app role's credentials**. All outputs are read and both roles assumed with the owner's
   credentials before any are exported.
5. **Seed script output line** had a quoting error after the ingestion had started.
6. **Next.js route announcer** also has `role="alert"`; the browser test matches the message text.
7. **Owner validation: "The admin token was not accepted."** The API accepted the token from
   `.env.admin` (curl 200) but the browser sent the line as printed by `grep`
   (`ADMIN_TOKEN=...`) or with spaces. TDD red: new page test failed. Fix: the page trims the value
   and removes an `ADMIN_TOKEN=` prefix. Frontend 49 tests at 100%.
8. **Owner validation: ingestion job list layout broken.** The plan page's global `li` grid styles
   also applied to the admin lists, squeezing each job into columns. The plan styles are now scoped
   to `.plan li`, and jobs and search results have their own card styles (status, time,
   statistics). Checked by screenshot.

## Things learned

- `bedrock:Retrieve` alone lets the app search: the query embedding is done by the Knowledge Base.
- Declaring `AMAZON_BEDROCK_TEXT` and `AMAZON_BEDROCK_METADATA` non-filterable on the S3 Vectors
  index was enough for ingestion to succeed with our metadata files.
- The Knowledge Base returns its own chunk ID in `x-amz-bedrock-kb-chunk-id`.

## Known limitations

- The source list query does not page; fine for tens of sources per subject.
- If the DynamoDB write fails after the S3 upload, the document is in the bucket without a record
  (the next upload of that version overwrites it).
- Local search is lexical (TF-IDF), so it ranks differently from the Knowledge Base.
- Admin responses do not return an `X-Trace-Id` header (plan responses do).
- The admin token is a shared secret until authentication (Slice 8).
