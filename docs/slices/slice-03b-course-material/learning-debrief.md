# Slice 3b learning debrief: Knowledge Bases, S3 Vectors and retrieval

## 1. What was built

```text
/admin (token) -> API --admin role--> S3 documents bucket (document + .metadata.json)
                      |                StartIngestionJob -> Knowledge Base
                      |                   chunk (300 tokens) -> Titan V2 (1,024 numbers) -> S3 Vectors
                      |--app role----> Retrieve (filter subject_id) -> ranked chunks with sources
                      '--------------> DynamoDB: source versions and ingestion jobs
```

## 2. Features and how they behaved

- **Embeddings.** Each chunk became a list of 1,024 numbers. A search embeds the question the same
  way and returns the nearest chunks. "isolated session for each user" found the Runtime page first
  (0.62) although the page says "isolated environment": similarity of meaning, not exact words.
- **S3 Vectors.** A vector bucket and an index (1,024 dimensions, cosine), billed only for what is
  stored and queried. The index needed the Knowledge Base's text keys marked non-filterable.
- **Knowledge Base.** Pointed at the documents bucket; an ingestion job read 8 documents, chunked,
  embedded and indexed them in 9 seconds. Re-running it syncs changes and deletions.
- **Metadata files.** `document.md.metadata.json` carried subject, title, URL and version; the
  `subject_id` filter kept AWS and Azure results apart, and the other fields came back for citations.
- **Retrieve vs RetrieveAndGenerate.** We used Retrieve only: the search returns passages, and in
  3c our own agent will decide what to do with them.
- **Two roles.** The app role can only search; the admin role can only manage documents and
  ingestion. `bedrock:Retrieve` was enough to search: the Knowledge Base embeds the query itself.

## 3. Walkthrough in AWS (us-east-2)

1. **Bedrock > Knowledge bases > study-planner-courses:** data source `approved-documents`, its sync
   history (job `BE6JTUGQEZ`), and "Test knowledge base" to query it from the console.
2. **S3 > Vector buckets > study-planner-vectors-…:** index `courses`, 8 vectors.
3. **S3 > study-planner-docs-…:** one folder per subject, each document with its metadata file.
4. **IAM > Roles:** `study-planner-admin` and `study-planner-knowledge-base`, and the new
   `SearchCourseMaterialOnly` statement on `study-planner-app`.
5. **CloudWatch > Transaction Search:** trace `ada0edc0ad2bf4ec651db666b86c32ab` (a search).

## 4. Measured

| Item | Result |
| --- | --- |
| Ingestion of 8 samples | 9 s, 8 indexed, 0 failed, about 1,000 tokens (about $0.00002) |
| Vectors | 8 (one chunk per short document) |
| Least-privilege checks | 13 of 13 passed |
| Secrets in 113 KB of stored spans | 0 |
| Idle cost | Under a cent per month |

## 5. What changes in production

- Real authentication and roles for administrators (Slice 8) instead of a shared token.
- Larger documents need a chunking choice (fixed, hierarchical or semantic) tested for quality.
- Automatic ingestion on upload (S3 events) once uploads are frequent.

## 6. Check your understanding

1. Why did the Runtime page rank first for words it does not contain?
2. Why must `AMAZON_BEDROCK_TEXT` be non-filterable on the S3 Vectors index?
3. Why can the app search without permission to call the Titan model?
4. What would happen to search results if an ingestion was never run after an upload?
5. Why does the subject filter come from the server and not from the user's query?

## 7. Hands-on exercise

In `/admin`, upload a new version of "AgentCore Runtime" with an extra paragraph, run a test search
before and after starting an ingestion, and compare the results. Then open "Test knowledge base" in
the console and try the same query.

## 8. What Slice 3c builds on

The agent gets `search_course_material`, backed by this exact search, decides when to search, and
cites the chunk IDs you see here.
