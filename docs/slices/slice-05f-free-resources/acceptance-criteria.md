# Slice 5f acceptance criteria (approved by the owner, 2026-11-22)

The numbers marked *(D#)* are the proposed defaults in `learning-brief.md` section 11.

## AC-01: Finding resources for a topic *(D1)*

- **The request:** `POST /plans/{id}/topics/{topic_id}/resources` by the plan's learner. Another
  learner, or a topic not in the plan's latest version, gives `404`.
- **Stored first:** if the topic already has picks younger than 30 days, they are returned with
  no search and no model call.

## AC-02: Real searches *(D3, D4, D5)*

- **Video:** `youtube_search` through the Gateway OpenAPI target; the key is added by AgentCore
  Identity as the `key` query parameter. Fixed `type=video`, `safeSearch=strict`,
  `maxResults=5`, `relevanceLanguage=en`.
- **Book:** `book_search` in the tool Lambda, Open Library `search.json`, only results whose
  `ebook_access` is `public` or `borrowable`, 5 results.
- **Article:** `article_search` in the tool Lambda, Wikipedia search, 5 results, with a
  `User-Agent` naming the app.
- **Course:** a keyword match against the curated catalog in code (about 30 entries).
- **Queries:** built by code from the topic title and the subject name, at most 100 characters.
  The goal is never sent.
- **Bounds:** 3 s per search; responses read up to a size limit; each kind may fail alone.

## AC-03: The picker *(D2)*

- **The request:** the plan's model gets the results as untrusted data (kind, ID, title, source,
  short description) and returns up to 3 picks `{kind, id, reason}` with structured outputs:
  native `outputConfig` where supported, Strands otherwise. Timeout 20 s.
- **Checks in code:** each ID was returned in this request for that kind; no duplicates; a
  reason of 1 to 120 characters that passes the 5b safe-text check.
- **Fallback:** a timeout, an error or a failed check gives the top result of each kind (up to
  3), labelled `source: fallback` with the reason.

## AC-04: Safe links *(D7)*

- **Built by code:** `https://www.youtube.com/watch?v=<videoId>`,
  `https://openlibrary.org<work key>`, `https://en.wikipedia.org/wiki/<title>`, or the catalog's
  own URL. IDs are checked against a strict pattern first.
- **Allow-listed domains only;** anything else is dropped before the model sees it.
- **Titles and sources:** pass the safe-text check, else the result is dropped; shown as plain
  text; links open in a new tab with `noopener noreferrer`.

## AC-05: Quota guard *(D3)*

- A conditional DynamoDB update counts YouTube searches per UTC day, stopping at 80. Beyond
  that, no YouTube call is made and the response says `videos: resting`.

## AC-06: Storage *(D6)*

- `RESOURCES#<topic_id>` on the plan's partition: picks, source, model, tokens, cost, time.
- `GET /plans/{id}` and every version's response include each topic's stored resources.
- A revision keeps resources for the topics that stay.

## AC-07: Failures

- One search failing leaves that kind out, listed in `missing`.
- Every search failing gives `503` "Free resources are unavailable right now." Nothing stored.

## AC-08: UI

- Each topic has **Find free resources**; the result shows up to 3 picks with a kind label
  (Video, Book, Article, Course), title, source, link and reason; a fallback is labelled.
- Notes for missing kinds and for the YouTube rest.

## AC-09: Infrastructure and security

- **Terraform:** the YouTube API key credential provider (ephemeral write-only key from
  `.env.youtube`), the OpenAPI target, two Lambda tools, Gateway role permissions (least
  privilege, as 5b), table permissions for the new items; checkov passes.
- **The key** never appears in plan, state, logs or traces (redaction test with a canary).
- **Least privilege:** the probes cover the new provider and secret.

## AC-10: Traces, tests and modes

- **Span:** `resources.find` with counts per kind, picked IDs, source, quota state, tokens;
  titles and queries as content.
- **Coverage:** TDD with 100% backend and frontend coverage.
- **Local modes *(D8)*:** `--fake` and `--local` use fixture results and a deterministic picker;
  no network.
- **Offline gates:** `./scripts/verify-slice-05f.sh` passes.
- **Browser:** find resources on a curated and a generated plan; the second click is instant.
- **Cloud check:** about 12 topics across 4 models and both kinds of plan, recording kinds
  found, picks, fallbacks, quota used and cost.

## Proposed defaults (for approval)

- D1 on demand per topic;
- D2 code searches, the model picks by ID, code checks, labelled fallback;
- D3 YouTube through the Gateway with an AgentCore Identity key, strict safe search, 80 a day;
- D4 Open Library and Wikipedia in the tool Lambda;
- D5 a curated course catalog;
- D6 stored per topic, 30 days;
- D7 URLs built by code on allow-listed domains;
- D8 fixtures and a deterministic picker offline.
