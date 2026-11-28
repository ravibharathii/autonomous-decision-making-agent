# Slice 3b acceptance criteria (approved by the owner on 2026-11-16)

## AC-01: Retrieval infrastructure from Terraform

`make cloud-plan` and `make cloud-apply` add, in us-east-2 and tagged `slice=3b`: a private,
encrypted documents bucket; an S3 Vectors vector bucket and index (1,024 dimensions, cosine, the
Knowledge Base text and metadata keys declared non-filterable); a Bedrock Knowledge Base
`study-planner-courses` using Titan Text Embeddings V2 and that index; an S3 data source on the
documents bucket; and the Knowledge Base service role (read documents, invoke the embedding model,
write and query the index, nothing else). The allow-list policy accepts these types and still
rejects OpenSearch Serverless; a re-plan shows no changes; `make cloud-down` removes them.

## AC-02: Least privilege for the new actions

The app role gains only `bedrock:Retrieve` on this Knowledge Base. A new role, `study-planner-admin`,
assumable only by the owner's IAM user, may write and delete objects in the documents bucket and
start and read ingestion jobs for this Knowledge Base, nothing else. In cloud mode the run script
assumes both roles; admin endpoints use only the admin credentials, search uses only the app
credentials. Verified: the app role cannot upload or start ingestion; the admin role cannot invoke
chat models; neither can retrieve from another Knowledge Base.

## AC-03: Admin UI protected by an admin token

An `/admin` page lets the administrator choose a subject, upload a source document (Markdown, text
or PDF, at most 2 MB) with its title, official HTTPS URL and version, list the subject's sources and
their ingestion status, and start an ingestion. Admin API calls without the correct token (from the
git-ignored `.env.admin`) return 401 and change nothing. The token is kept only in the page's memory
for the session and never appears in logs or traces. Invalid file types, sizes, unknown subjects
and non-HTTPS URLs are rejected with clear messages and change nothing.

## AC-04: Source registry and versions in DynamoDB

Each registered source is a DynamoDB item under its subject (title, official URL, version, document
key, registered-at), written only after the document upload succeeds. Uploading a new version of the
same source keeps the earlier version's record and marks the new one current; only the current
version's document is in the bucket for ingestion. Ingestion jobs are recorded with their status
(starting, in progress, complete, failed) and the statistics Bedrock reports.

## AC-05: Test search through one retriever contract

A retriever port takes a query, a subject and a result limit, and returns ranked chunks with chunk
ID, text, score, source title, official URL and version. The Knowledge Base adapter calls `Retrieve`
with a subject metadata filter, so results never come from another subject. The `/admin` test search
shows these results. With `--fake` and `--local`, a local in-process adapter searches the same
documents with no AWS calls or cost; automated tests use it and never call AWS.

## AC-06: Visible in traces

Upload, ingestion start, status refresh and test search each produce a trace with the API span,
the DynamoDB writes, and in cloud mode the S3, ingestion and `Retrieve` calls, including the query
and returned chunk IDs and scores. The sanitizer removes the admin token.

## AC-07: Cost evidence

The evidence records Titan embedding tokens for a full ingestion of the sample material, the
S3 Vectors index size and query count, and a cost estimate. Idle cost stays under $1 per month.

## Sample material

Sample documents for both subjects are short original summaries written for this project, each
linking to the official page it summarises. The owner can replace them through the admin UI.
