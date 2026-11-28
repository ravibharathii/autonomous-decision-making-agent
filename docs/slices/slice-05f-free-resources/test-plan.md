# Slice 5f test plan

Work is test-first, with 100% backend and frontend coverage. No test calls AWS, Google, Open
Library or Wikipedia.

| Layer | What it proves | AC |
| --- | --- | --- |
| Tools (Lambda code) | `book_search`: the fixed Open Library URL, only `public` or `borrowable`, 5 results, IDs and titles; `article_search`: the fixed Wikipedia URL and `User-Agent`, page IDs, snippets without markup; query rules; an unreachable or oversized response is an error; the canned offline answers | AC-02 |
| Tools port | The resource tools are app-only (no agent can reach them); discovery and calls through `call_app_only`; the local port answers YouTube, books and articles offline | AC-02, AC-09 |
| Domain: candidates | URLs built by code from IDs (YouTube 11 characters, `/works/OL…W`, numeric page IDs); bad IDs, unsafe titles and other domains dropped; the course catalog match and its domains | AC-02, AC-04 |
| Domain: picker | The schema (an enum of the returned IDs, `additionalProperties: false`); valid picks; unknown IDs, duplicates, bad reasons, errors and timeouts fall back labelled; native request shape; Strands; the deterministic picker | AC-03 |
| Domain: finding | All kinds; one kind failing (`missing`); every kind failing (an error); the YouTube quota resting; the span with counts and content | AC-02, AC-05, AC-07, AC-10 |
| Quota | The daily counter stops at the limit (conditional update on DynamoDB Local); in memory offline | AC-05 |
| Integration (DynamoDB Local) | `RESOURCES#<topic_id>` round-trips; read with every version; ignored by older readers | AC-06 |
| Contract | `POST …/topics/{topic_id}/resources`: owner and topic checks (`404`); stored picks returned with no search; 30-day age; `503` with nothing stored; resources on `GET` and versions; revisions keep them; generated plans too | AC-01, AC-06, AC-07 |
| Telemetry | A YouTube key in any span attribute is redacted | AC-09 |
| Infra | The provider takes the key write-only and ephemeral; the target reaches only the fixed search URL with fixed parameters and the key as the `key` query parameter; the gateway role reads only this key; the Lambda schema matches the allow-list | AC-09 |
| Frontend | **Find free resources**, the list with kinds, sources, links and reasons, fallback and missing notes, stored resources shown at once, failures | AC-08 |
| Browser | Resources on a curated and a generated plan; the second click is instant | AC-10 |
| Cloud, opt-in | `cloud-resources-check.sh`: about 12 topics across 4 models, kinds found, picks, fallbacks, quota and cost | AC-10 |
