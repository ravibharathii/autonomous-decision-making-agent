# Slice 5f learning brief: free learning resources for each topic

- **Status:** approved by the owner on 2026-11-22, with the defaults D1 to D8.
- **Owner request, 2026-11-22:** "for each topic resource links like youtube, videos, books and
  other freely available online resources".
- **Owner decisions already made:**
  - its own slice after 5e (admin subjects as data move to 5g);
  - links come from **real search APIs**, and the model may attach a result only by its ID,
    never write a URL;
  - the first version covers YouTube videos, free books, articles and docs, and free courses.
- **Builds on:**
  - Slice 3c and 5a: results attached only by ID, checked by code (citations, AWS updates);
  - Slice 5a and 5b: read-only tools through AgentCore Gateway, an API key held by AgentCore
    Identity;
  - Slice 5d and 5e: structured outputs, and topics with titles for every plan.

## 1. What you will be able to do at the end

- **Find free resources for a topic.** On any plan, curated or generated, each topic has
  **Find free resources**. One click shows up to three picks, each labelled by kind:
  - **Video:** a YouTube video, for example "Kubernetes Operators Explained" (channel, length);
  - **Book:** a free or borrowable book on Open Library or the Internet Archive;
  - **Article:** a Wikipedia article;
  - **Course:** a free course from a short curated catalog (for example MIT OpenCourseWare,
    freeCodeCamp, Khan Academy, CS50), when one matches.
- **Trust the links.** Every link was returned by a real search in this request, and code
  built the URL from the result's ID, on an allow-listed domain. The model only chose which
  results to show and wrote a one-line reason.
- **Explain the main ideas:**
  - why "choose by ID from real results" beats "the model suggests a URL";
  - API quotas as a design limit (YouTube allows about 100 searches a day by default);
  - fetching external content safely: fixed endpoints, size and time bounds, untrusted titles.

## 2. Features and concepts

### Real searches, four kinds

| Kind | Source | How it is called | Key | Limits |
| --- | --- | --- | --- | --- |
| Video | YouTube Data API v3 `search.list` | **Gateway OpenAPI target** (as 5b), the key from AgentCore Identity sent as the `key` query parameter (`credential_location = QUERY_PARAMETER`) | Yes, owner creates it | 100 quota units per search, 10,000 units a day by default: **about 100 searches a day** |
| Book | Open Library `search.json` | **Tool Lambda** (as What's New in 5a): a fixed URL, only `ebook_access` = `public` or `borrowable` | No | Be polite: one search per request, a `User-Agent` |
| Article | Wikipedia search API | **Tool Lambda**: a fixed URL | No | A `User-Agent` naming the app, as Wikimedia asks |
| Course | A curated catalog (about 30 free courses with keywords) | **Code**: a keyword match, no network *(D5)* | No | Covers common subjects only |

Fixed search parameters, set by the server: YouTube `type=video`, `safeSearch=strict`,
`maxResults=5`; Open Library 5 results; Wikipedia 5 results. The model never chooses an
endpoint, a domain or a parameter, only the query words (at most 100 characters).

### Who chooses *(D2)*

1. **Code searches** each kind with the topic's title and the subject (for example
   "Custom resources Kubernetes operators").
2. **The plan's model picks** up to 3 results by ID, with a reason of at most 120 characters,
   using structured outputs (native, or Strands for Nova and gpt-oss), as in 5d.
3. **Code checks** every picked ID against the results returned in this request. A failure, a
   timeout or an invalid pick falls back to the top result of each kind, **labelled**.

### On demand, then stored *(D1, D6)*

- **When:** a topic's resources are found only when the learner asks, so a plan never spends
  quota or tokens on topics nobody opens. This keeps YouTube within about 100 searches a day.
- **Stored:** the picks are saved on the plan per topic (`RESOURCES#<topic_id>`), shown again on
  every later visit and every version that has the topic, with no new searches.
- **Refresh:** none in 5f. A learner who wants new picks can ask again after 30 days.

### Safe links *(D7)*

- **URLs are built by code** from IDs, for example `https://www.youtube.com/watch?v=<videoId>`
  or `https://openlibrary.org<work key>`, never copied from a response or written by the model.
- **Allow-listed domains:** `youtube.com`, `openlibrary.org`, `archive.org`, `wikipedia.org`,
  and the course catalog's domains.
- **Untrusted text:** titles, channel names and descriptions from the APIs are data. They pass
  the 5b safe-text check, are shown as plain text, and are passed to the model as data only.
- **Quota guard:** a daily counter (DynamoDB, conditional update) stops YouTube searches at 80 a
  day; after that, videos are skipped with a note "Video search is resting until tomorrow".

### Courses: why a catalog *(D5)*

MIT OpenCourseWare and freeCodeCamp publish no documented search API (OCW's site uses an
undocumented internal one, which this app should not rely on). A small catalog in code, each
entry with a title, provider, URL and keywords, is honest about its coverage: many subjects get
no course. 5g (admin subjects as data) can later make this catalog editable.

## 3. Data flow

```mermaid
flowchart LR
    subgraph Browser
        UI["Topic: Find free resources"]
        RES["Video, Book, Article, Course with reasons"]
    end

    subgraph API["FastAPI on your machine"]
        EP["POST /plans/id/topics/topic_id/resources"]
        SR["Searches (code)"]
        PK["Resource picker (the plan's model)"]
        CK["Checks (code): IDs, domains, safe text"]
        CAT["Course catalog (code)"]
    end

    subgraph AWS
        GW["AgentCore Gateway"]
        ID["AgentCore Identity: YouTube key"]
        LM["Tool Lambda: Open Library, Wikipedia"]
        BR["Bedrock"]
        DDB[("DynamoDB: RESOURCES per topic, quota counter")]
    end

    YT["YouTube Data API"]
    OL["Open Library and Wikipedia"]

    UI -->|"1. topic"| EP
    EP -->|"2. stored already?"| DDB
    EP -->|"3. title and subject"| SR
    SR -->|"4. youtube_search"| GW
    GW -->|"5. key"| ID
    GW -->|"6. search"| YT
    SR -->|"7. book_search, article_search"| GW
    GW --> LM
    LM -->|"8. fixed URLs"| OL
    SR -->|"9. keyword match"| CAT
    SR -->|"10. results with IDs"| PK
    PK <-->|"11. picks by ID"| BR
    PK -->|"12. picks"| CK
    CK -->|"13. store"| DDB
    EP -->|"14. resources"| RES
```

| Learner action | API call | What changes in 5f |
| --- | --- | --- |
| Finds resources for a topic | `POST /plans/{id}/topics/{topic_id}/resources` | Stored picks if any; otherwise search, pick, check, store; `200` |
| Opens the plan later | `GET /plans/{id}` | Each topic carries its stored resources |
| Revises the plan | existing endpoint | Topics that stay keep their resources |

## 4. API flow (draft)

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant DB as DynamoDB
    participant T as Tools via Gateway
    participant BR as Bedrock (the plan's model)

    L->>API: POST /plans/{id}/topics/custom-resources/resources
    alt The topic is not in the plan
        API-->>L: 404
    end
    API->>DB: Get RESOURCES for the topic
    alt Stored
        DB-->>API: picks
        API-->>L: 200 the stored picks, no search
    end
    API->>DB: conditional add to the day's YouTube count
    alt Under 80 today
        API->>T: youtube_search(title and subject)
    else Limit reached
        API->>API: skip videos, note it
    end
    API->>T: book_search and article_search
    API->>API: course catalog match
    T-->>API: up to 5 results per kind, each with an ID
    API->>BR: results as data, pick up to 3 by ID with reasons
    alt Valid picks
        BR-->>API: IDs and reasons
    else Timeout, error or an unknown ID
        API->>API: the top result of each kind, labelled fallback
    end
    API->>DB: Put RESOURCES for the topic
    API-->>L: 200 picks with kind, title, source, link built by code, reason
```

## 5. Where it sits, and what we leave out

Left out of 5f:
- **paid resources and affiliate links;**
- **the learner rating or hiding resources** (later, with AgentCore Memory);
- **refreshing picks** before 30 days;
- **an editable course catalog** (5g);
- **non-English resources** (YouTube `relevanceLanguage` is fixed to English).

## 6. Alternatives and trade-offs

| Option | For | Against | Proposal |
| --- | --- | --- | --- |
| Code searches, model picks by ID, code checks | Real links; relevance from the model; bounded cost | One model call per topic | **Use** |
| Top results only, no model | Free and fast | Less relevant; no reason shown | The fallback |
| The model suggests URLs, code fetches to verify | No search APIs | A live page can still be wrong or poor; SSRF risk when fetching model URLs | No (owner decision) |
| An agent with the search tools in a loop | Flexible queries | More turns and quota; harder to bound | No |
| Resources at plan creation for every topic | Ready at once | Quota: a 7-topic plan uses 7 of about 100 daily YouTube searches; slower plans | No *(D1)* |

## 7. Cost (ADR 0002)

| Item | Estimate |
| --- | --- |
| YouTube, Open Library, Wikipedia | Free (YouTube within its daily quota) |
| Resource pick per topic: about 1,500 input and 300 output tokens | Haiku about $0.003; open-weight models under $0.001 |
| Secrets Manager secret for the YouTube key (created by AgentCore Identity) | about $0.40 a month |
| Lambda and Gateway calls | well under $0.01 a month at this use |

The cloud check is about 12 topics across 4 models, about $0.03.

## 8. Security, privacy and failure modes

- **The YouTube key:** in a git-ignored `.env.youtube`, passed to Terraform as an ephemeral,
  write-only value (as the GitHub token in 5b); never in plan, state, logs or traces.
- **No SSRF:** every endpoint is fixed in the Lambda or the OpenAPI schema; the model supplies
  only words.
- **Untrusted external text:** checked with the 5b safe-text rules, plain text only, passed to
  the model as data.
- **What the learner sends:** only the topic ID. The search query is built by code from the
  topic title and subject; the goal is not sent to Google or Wikipedia.
- **Failures:**

  | Case | Result |
  | --- | --- |
  | One search fails or times out (3 s) | That kind is missing, noted; the others still show |
  | Every search fails | `503` "Free resources are unavailable right now." Nothing stored |
  | The picker fails | The top result of each kind, labelled fallback, stored |
  | YouTube limit reached | No videos, with a note; nothing else changes |

- **Traces:** `resources.find`, with the counts per kind, the picked IDs, the source (agent or
  fallback), quota state and tokens. Titles and queries are content.

## 9. What to observe while we build

- The YouTube request at the Gateway with the key added by AgentCore Identity (never in the
  app's own request).
- A picker answer that names an ID not in the results, rejected by code.
- `RESOURCES#<topic_id>` in DynamoDB, reused on the second click with no new search.

## 10. Read first

- [YouTube Data API: quota costs](https://developers.google.com/youtube/v3/determine_quota_cost)
- [Open Library Search API](https://openlibrary.org/dev/docs/api/search)
- [AgentCore Gateway: target authorization (API key location)](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/gateway-building-adding-targets-authorization.html)

## 11. Decisions for the owner

| # | Question | Proposed default |
| --- | --- | --- |
| D1 | When are resources found? | On demand, per topic, when the learner clicks **Find free resources** |
| D2 | Who chooses? | Code searches, the plan's model picks up to 3 by ID with a reason, code checks; fallback: the top result per kind, labelled |
| D3 | YouTube | Gateway OpenAPI target, key via AgentCore Identity as a query parameter; `type=video`, `safeSearch=strict`, 5 results; a code guard at 80 searches a day |
| D4 | Books and articles | The tool Lambda with fixed URLs: Open Library (only `public` or `borrowable`), Wikipedia |
| D5 | Courses | A curated catalog of about 30 free courses in code, matched by keywords; many subjects get none |
| D6 | Storage | Per plan and topic, kept across versions; ask again only after 30 days |
| D7 | Links | URLs built by code from IDs on allow-listed domains; titles are plain text after the safe-text check |
| D8 | `--fake` and `--local` | Fixture search results (no network) and a deterministic picker |
| — | Owner action | Create a Google Cloud project with the YouTube Data API v3 enabled and an API key restricted to that API; put it in `.env.youtube` |
