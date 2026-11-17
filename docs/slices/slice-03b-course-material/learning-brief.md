# Slice 3b learning brief: administrator-managed course material and retrieval

- Date: 2026-11-16. Presented before acceptance criteria (AI_HANDOFF.md 4.1).
- Governing decisions: ADR 0002 (pay-per-use, per-slice IaC), ADR 0003 (tracing with content).
- Builds on Slice 3a: the same Terraform, allow-list policy, least-privilege role and traces.
- Owner decision (2026-11-16): the original Slice 3b is split. 3b builds the course material
  pipeline and retrieval; 3c gives the agent the search tool (the first agentic loop).

## 1. What you will be able to do at the end

An administrator opens `/admin`, uploads approved course documents for a subject, starts an
ingestion and watches its status. A "test search" box on the same page queries the material and
shows the matching chunks with scores and source links: the same search the agent will use in 3c.

```text
Admin UI -> API (admin token) -> S3 documents bucket (subject prefix + metadata file)
                               -> DynamoDB source registry (versions)
                               -> StartIngestionJob -> Knowledge Base
                                    (chunk -> Titan embeddings -> S3 Vectors index)
Test search -> API -> Retrieve (filter: subject) -> chunks, scores, sources
Local modes: the same search over the same documents, in process, $0
```

## 2. Features and concepts

### Embeddings and vector search

- An **embedding** turns text into a list of numbers (a vector, 1,024 by default with Titan Text
  Embeddings V2). Texts with similar meaning have nearby vectors.
- **Chunking** splits documents into pieces (for example about 300 tokens with overlap) before
  embedding, so a search returns a relevant paragraph, not a whole document.
- **Similarity search** embeds the query and returns the nearest chunks (cosine distance), with a
  score. **Metadata filters** (for example `subject_id = aws-bedrock-agentcore`) narrow the search.

### Amazon S3 Vectors

- S3 storage with native vector indexes: a **vector bucket** holds **vector indexes**; you pay for
  storage, writes and queries, with no cluster running. Generally available since December 2025,
  including US East (Ohio). This is the pay-per-use vector store that ADR 0002 needs:
  OpenSearch Serverless (the console default) bills for capacity even when idle and stays banned.
- Gotcha to confirm while building: filterable metadata per vector is small (about 2 KB), so the
  Knowledge Base's chunk text and metadata keys must be declared **non-filterable** on the index,
  or ingestion fails.

### Amazon Bedrock Knowledge Bases (confirmed: S3 Vectors is a supported store)

- A managed retrieval pipeline: a **data source** (our S3 documents bucket), an **embedding model**
  (Titan V2), a **vector store** (S3 Vectors, `storage_configuration.type = "S3_VECTORS"`).
- **Ingestion job** (`StartIngestionJob`): reads changed documents, chunks, embeds and writes
  vectors. Re-running it syncs adds, edits and deletions. Ingestion is a run-time action, not a
  Terraform resource.
- **Retrieve API** returns chunks, scores and source locations; **RetrieveAndGenerate** would also
  call a model, but our agent does the generation, so we use Retrieve only.
- **Metadata files** (`doc.md.metadata.json` next to each document) carry `subject_id`,
  `source_url` and `version` for filtering and citations.
- The Knowledge Base needs its own **service role** (read the documents bucket, call the embedding
  model, write the vector index). Our app role gains only `bedrock:Retrieve` on this one Knowledge
  Base.
- No charge for the Knowledge Base itself: you pay for embeddings, S3 Vectors and S3.

### Administrator-managed sources

- A source registry in DynamoDB (`SUBJECT#id` / `SOURCE#...` items: URL, title, version,
  approved-by, ingested-at), written by an admin command, not by learners.
- Versioning: a document's version is in its metadata; re-ingestion replaces old chunks.
- A **retriever port** with two adapters, Knowledge Base and local, so the admin test search and
  the 3c agent tool share one contract (query and subject in, ranked chunks with source out).

## 3. Expected cost

Prices are from AWS announcements and third-party summaries, re-checked on the pricing pages
(region US East (Ohio)) before apply.

| Item | Pricing basis | Expected for this project |
| --- | --- | --- |
| Titan Text Embeddings V2 | About $0.02 per 1M tokens (one source says $0.20; verify) | 20 documents ≈ 200K tokens ≈ under $0.05 per full ingestion |
| S3 Vectors storage | About $0.06 per GB-month | A few MB: under $0.01/month |
| S3 Vectors writes and queries | About $0.20 per GB written, $2.50 per 1M queries | Fractions of a cent |
| Documents bucket | S3 standard | Under $0.01/month |
| Knowledge Base | No charge of its own | $0 |

Idle cost stays cents per month, within the $1 ceiling.

## 4. Alternatives considered

- **Knowledge Base on S3 Vectors (recommended):** the Bedrock feature to learn, fully managed
  ingestion, pay per use.
- **Our own pipeline:** Titan embeddings + S3 Vectors API directly. More internals visible, but we
  would rebuild chunking and sync, and skip the Knowledge Bases feature.
- **OpenSearch Serverless or Aurora pgvector:** banned by ADR 0002 (idle cost).

## 5. Failure modes to expect

- Ingestion fails on the metadata size limit if the index's non-filterable keys are not set.
- Retrieval returns nothing until an ingestion job has finished.
- Uploads of the wrong type or size, or a missing admin token, must change nothing.
- Local and Knowledge Base search rank results differently (different embeddings).

## 6. What you will see in AWS

- **Bedrock > Knowledge bases > study-planner-courses:** data source, sync history, a test query.
- **S3 > Vector buckets:** the index and its vector count.
- **S3 > the documents bucket:** documents per subject with metadata files.
- **Transaction Search:** admin traces with `S3.PutObject`, `BedrockAgent.StartIngestionJob` and
  `BedrockAgentRuntime.Retrieve` spans.

## 7. Official documentation to read

- Knowledge Bases with S3 Vectors (API): https://docs.aws.amazon.com/bedrock/latest/APIReference/API_agent_S3VectorsConfiguration.html
- S3 Vectors GA announcement: https://aws.amazon.com/blogs/aws/amazon-s3-vectors-now-generally-available-with-increased-scale-and-performance
- Titan Text Embeddings V2 model card: https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-titan-text-embeddings-v2.html

## 8. Decisions needed before acceptance criteria

1. Retrieval: Knowledge Base on S3 Vectors (recommended) or our own embedding pipeline.
2. Course material: a small curated set of official documents saved as files by the admin
   (recommended), or the Knowledge Base web crawler on official URLs.
3. Retrieval in `--local` and `--fake` modes: a local in-process retriever over the same documents
   (recommended, $0) or always the AWS Knowledge Base (small cost per plan).
4. Scope: admin registration as a command-line script plus ingestion (recommended), with an admin
   UI left for later.

## 9. Owner decisions (2026-11-16)

1. Retrieval: Bedrock Knowledge Base on S3 Vectors with Titan Text Embeddings V2.
2. Course material: curated files supplied by the administrator, with metadata.
3. `--local` and `--fake` modes use a local in-process retriever over the same documents ($0).
4. Admin registration through an admin UI in Slice 3b. Until authentication (Slice 8) the admin
   UI and API are protected by an admin token held in a git-ignored file.
