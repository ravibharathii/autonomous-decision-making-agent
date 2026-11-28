# Slice 5f implementation evidence

## Step 0: the owner's YouTube key (2026-11-22)

- A Google Cloud project with the YouTube Data API v3 enabled; the key is restricted to that API.
- `.env.youtube` (mode 600) is git-ignored, and was added to `.gitignore` before the key existed.
- One direct search with `safeSearch=strict` returned "Kubernetes Operator simply explained in
  10 mins" (100 quota units).

## The build, test-first

| Layer | Files |
| --- | --- |
| Lambda tools | `study_planner_tools/free_resources.py`: `book_search` (Open Library, only `public` or `borrowable`) and `article_search` (Wikipedia), fixed hosts, 3 s, 1 MB, a `User-Agent`; offline `canned_get`. `handler.py` runs both |
| Tools port | `tool_gateway.py`: `youtube_search`, `book_search`, `article_search` are app-only (`RESOURCE_TOOLS`), never offered to an agent; `youtube_arguments` fixes every parameter but the words; `fake_youtube.py` offline |
| Domain | `resources.py`: candidates with URLs built by code from checked IDs (YouTube 11 characters, `/works/OL…W`, numeric page IDs); YouTube text unescaped, then the 5b safe-text check; `course_catalog.json` (24 courses, every URL checked live); `pick_schema` (an enum of the returned IDs); native, Strands and deterministic pickers; checks and a labelled fallback; `InMemoryQuota`; prompt `resource_picker_v1` |
| Storage | `TopicResources` and `ResourcePick`; `RESOURCES#<topic_id>` with an owner condition; `DynamoDBQuota` (`QUOTA#youtube`, one item per UTC day, a conditional `ADD`); every version reads them |
| API | `POST /plans/{id}/topics/{topic_id}/resources` (stored picks for 30 days, `404`, `503`); `resources` on each activity; the picker's tokens priced on Bedrock |
| Telemetry | Google API keys redacted wherever they appear |
| UI | `resources.tsx`: **Find free resources**, kind labels, links opened `noopener noreferrer` (https only), reasons, fallback, missing and resting notes; stored picks shown at once |
| Infra | `youtube.tf`: the AgentCore Identity key (`api_key_wo`, ephemeral), the OpenAPI target (fixed URL, one-value enums, the key as the `key` query parameter), the gateway role's read of this key only; `tools.tf`: two more Lambda tools; the Makefile reads `.env.youtube` |
| Scripts | `verify-slice-05f.sh`, `cloud-resources-check.sh`; two new least-privilege probes |

### Acceptance criteria and their proof

| AC | Proof |
| --- | --- |
| AC-01 | Contract: `404` for another learner or a topic off the plan; stored picks with no search; 30 days, an unreadable date |
| AC-02 | `tests/tools/test_resource_sources.py`; `tests/unit/test_resource_tools.py`; the Gateway smoke test (all three tools); cloud: 12 of 12 topics with no failed search |
| AC-03 | `tests/domain/test_resources.py` (schema, valid picks, 8 invalid cases, timeout, the three pickers); cloud: 12 of 12 agent picks |
| AC-04 | URL and ID tests; unsafe and escaped titles; catalog domains; the UI renders only https links |
| AC-05 | `InMemoryQuota` and `DynamoDBQuota` on DynamoDB Local; contract "videos resting" |
| AC-06 | `tests/integration/test_resources_repository.py`; contract: resources on `GET`, versions and revisions |
| AC-07 | Domain: one kind missing, every kind failing; contract `503` with nothing stored |
| AC-08 | `tests/resources.test.tsx`, `tests/resourcesApi.test.ts`; `e2e/free-resources.spec.ts` |
| AC-09 | `tests/infra/test_youtube_terraform.py`; checkov; key absent from plan, state and logs; least privilege 42/42 |
| AC-10 | The `resources.find` span; `verify-slice-05f.sh`; `cloud-resources-check.sh` |

### Commands and results

- **`make cloud-plan` and `make cloud-apply`:** 3 added (the provider, the target, the role
  policy), 2 changed (the Lambda and its target), 0 destroyed; the pay-per-use policy passed.
  `grep AIza` finds nothing in `plan.json`; in state, `api_key` and `api_key_wo` are empty.
- **`./scripts/verify-slice-05f.sh`:** exit 0.
  - Checkov: 102 passed and 0 failed.
  - Backend: **771 tests, 100%**.
  - Frontend: **162 tests, 100%** on all four measures.
  - Browser: **23 Chromium tests**.
  - The Langfuse trace check passed.
- **`./scripts/verify-least-privilege.sh`:** 42 of 42, including the YouTube secret denied to the
  app and admin roles.
- **`./scripts/cloud-resources-check.sh`** (second run, after the two fixes below):

| Model | Plan | Topic | Picks | Request | Cost |
| --- | --- | --- | --- | --- | --- |
| Haiku 4.5 | AWS Bedrock AgentCore (curated) | Agent Fundamentals | video, video, course | 3 s | $0.0021 |
| Haiku 4.5 | | Strands Fundamentals | video, video, course | 2 s | $0.0019 |
| Haiku 4.5 | | Bedrock Models | video, video, course | 3 s | $0.0026 |
| Qwen3 235B | Kubernetes operators (generated) | Kubernetes basics | course, course, video | 3 s | $0.0003 |
| Qwen3 235B | | Custom resources | video, video, video | 2 s | $0.0003 |
| Qwen3 235B | | Controllers | video, video, video | 3 s | $0.0004 |
| Nova 2 Lite | Music theory (generated) | Basic music theory | video, book, article | 2 s | $0.0010 |
| Nova 2 Lite | | Scales and keys | video, video, article | 3 s | $0.0011 |
| Nova 2 Lite | | Chord construction | video, video, article | 2 s | $0.0010 |
| gpt-oss-120b | Sourdough baking (generated) | Starter basics | video, video, article | 3 s | $0.0005 |
| gpt-oss-120b | | Dough mixing | video, article, video | 3 s | $0.0004 |
| gpt-oss-120b | | Bulk fermentation | video, video, article | 4 s | $0.0005 |

  Every topic: `source: agent`, no fallback, no missing kind, videos `ok`. The repeat of the
  first topic came from storage in under a second, with no search.
- **Slice spend:** Bedrock about $0.025 (two cloud checks); YouTube about 2,700 of the
  10,000 free daily units.

### Findings

1. **Real links, chosen by ID, worked on both paths.** 24 of 24 topics across both runs got the
   model's own picks; the enum of returned IDs meant no pick could be invented.
2. **Free books are rare for new technology.** Open Library had 20 results for "Kubernetes
   operators", all `no_ebook`. Python, music theory and sourdough each had 4 or 5 free or
   borrowable books. The filter is right; the gap is real.
3. **Videos dominate.** 24 of 36 picks in the second run were videos. Prefer-variety is a soft rule; the model
   picks what looks best.
4. **Haiku leans on the generic course.** On the AWS plan it picked "AWS Skill Builder free
   courses" for every topic: true but not specific. A catalog with deeper links per topic would
   help (5g, an editable catalog).

### Defects found and fixed

- **Escaped YouTube titles.** The API returns `&amp;` and `&#39;`; the first cloud run showed
  them. Titles, channels and descriptions are now unescaped before the safe-text check (a test
  proves an escaped `<script>` is then dropped).
- **Picks followed the goal, not the topic.** For "Strands Fundamentals" Haiku first picked
  deployment videos "matching your deployment goal". The prompt now says the topic decides and
  the goal only breaks ties; the second run picked Strands videos.
- **Two course URLs were dead or unverifiable** (MIT 14.01 404, OpenLearn 403 to scripts); both
  were dropped before the catalog was used, and the freeCodeCamp URL now points where it
  redirects.
- **A duplicate test module name** (`test_free_resources.py` in two folders) broke collection;
  the tools one is now `test_resource_sources.py`.
- **Exact-shape tests** now include `resources: null` on each activity.

### Known limitations

- **No refresh before 30 days,** and no rating or hiding of picks.
- **The quota count has no time-to-live:** one small item per day stays in the table.
- **English only** (`relevanceLanguage=en`).
- **The course catalog is fixed in code** (24 entries): many subjects get no course.
