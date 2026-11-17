# Slice 3b test plan

Every automated test is offline: AWS clients are replaced by botocore `Stubber` responses or by the
local adapters; DynamoDB tests use DynamoDB Local. Real AWS checks are opt-in scripts run after the
owner approves the Terraform plan.

| AC | Level | Test |
| --- | --- | --- |
| AC-01 | Policy unit | Allow-list accepts the S3 Vectors bucket and index, Knowledge Base and data source; rejects a Knowledge Base whose storage is not `S3_VECTORS`; still rejects OpenSearch Serverless. |
| AC-01 | Infra gate | `make infra-check` (fmt, validate, checkov); `make cloud-plan` runs the policy on the real plan; a second plan shows no changes. |
| AC-02 | Opt-in AWS | `verify-least-privilege.sh`: app role denied `PutObject` and `StartIngestionJob`; admin role denied `Converse`; both denied `Retrieve` on another Knowledge Base; app role allowed `Retrieve` on ours. |
| AC-02 | Unit | Cloud admin adapters are built only from the admin credentials; search only from the default (app) credentials. |
| AC-03 | Contract | Admin endpoints: 401 without or with a wrong token (nothing stored); 503 when no admin token is configured; upload validation (type, 2 MB size, unknown subject, non-HTTPS URL, empty title or version) with 4xx and nothing stored. |
| AC-03 | Frontend unit | `/admin` page: token kept in memory only (not in storage), upload form, sources list, ingestion start and status, test search, error messages. |
| AC-03 | Browser | Admin journey: enter token, upload a sample, ingest, search, see the result. |
| AC-04 | Unit + integration | Registry: first version current; a second version keeps the first record and becomes current; the same version twice is a 409; registry write happens only after the document store succeeds; ingestion jobs recorded and refreshed until a terminal status. Integration against DynamoDB Local. |
| AC-04 | Unit | S3 document store writes the document and its `.metadata.json` with subject, source, title, URL and version; a new version with another file type deletes the old object. |
| AC-05 | Unit | Knowledge Base retriever sends the subject filter and limit and maps chunk ID, text, score and source; local retriever chunks Markdown, text and PDF and ranks by relevance; both satisfy one contract test; local search sees only ingested documents of that subject. |
| AC-06 | Contract | Upload, ingestion and search spans carry the operation attributes and chunk IDs and scores; the admin token never appears in any span. |
| AC-07 | Opt-in AWS | Full ingestion of the sample material; Titan tokens, index size and query count recorded in the evidence. |
