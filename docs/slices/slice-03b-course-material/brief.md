# Slice 3b brief: administrator-managed course material and retrieval

- Status: Validated by the owner on 2026-11-17.
- Learning brief: `learning-brief.md`. Acceptance criteria: `acceptance-criteria.md` (approved
  2026-11-16). Evidence: `implementation-evidence.md`. Debrief: `learning-debrief.md`.

## Outcome

An administrator opens `/admin`, unlocks it with the admin token, uploads approved documents per
subject, starts an ingestion, watches its status, and runs a test search that returns ranked chunks
with their sources. In cloud mode this is S3, a Bedrock Knowledge Base with Titan Text Embeddings
V2 and an S3 Vectors index; locally it is files on disk and a TF-IDF search at no cost.

## How to run

```bash
./scripts/run-app.sh --cloud            # or --local / no flag for the free local adapters
./scripts/seed-course-material.sh       # upload the 8 samples and start an ingestion
grep ADMIN_TOKEN .env.admin             # the token for http://127.0.0.1:3000/admin
./scripts/verify-slice-03b.sh           # offline gates
./scripts/verify-least-privilege.sh     # opt-in AWS checks of both roles
```
