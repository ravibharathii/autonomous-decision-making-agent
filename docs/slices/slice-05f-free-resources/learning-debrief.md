# Slice 5f learning debrief: free learning resources for each topic

`brief.md` shows where the data lives and moves. This section walks through each changed call,
as measured on 2026-11-22.

## 1. What was built

### 1.1 `POST /plans/{id}/topics/{topic_id}/resources`

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant DB as DynamoDB
    participant GW as AgentCore Gateway
    participant ID as AgentCore Identity
    participant YT as YouTube Data API
    participant LM as Tool Lambda
    participant BR as Bedrock (the plan's model)

    L->>API: Find free resources for Custom resources
    alt Another learner, or the topic is not in the plan
        API-->>L: 404
    end
    API->>DB: Get the plan with its RESOURCES items
    alt Picks stored less than 30 days ago
        API-->>L: 200 the stored picks, no search, no model call
    end
    API->>DB: ADD 1 to QUOTA youtube for today, only if under 80
    par Video, if the count allowed it
        API->>GW: youtube_search(words, fixed parameters), SigV4 as the app role
        GW->>ID: the YouTube key (gateway role only)
        GW->>YT: GET /youtube/v3/search with the key as a query parameter
        YT-->>API: up to 5 videos
    and Book
        API->>GW: book_search(words)
        GW->>LM: Open Library, free or borrowable only
        LM-->>API: up to 5 books
    and Article
        API->>GW: article_search(words)
        GW->>LM: Wikipedia
        LM-->>API: up to 5 articles
    end
    API->>API: course catalog match, URLs built from IDs, unescape and safe-text check
    alt Every search failed
        API-->>L: 503 Free resources are unavailable right now, nothing stored
    end
    API->>BR: results as data (no URLs), schema with an enum of the returned IDs
    alt Up to 3 known IDs with short safe reasons (24 of 24 in the cloud)
        BR-->>API: picks
    else Timeout (20 s), error, or a failed check
        API->>API: the top result of each kind, labelled fallback
    end
    API->>DB: Put RESOURCES custom-resources (owner condition)
    API-->>L: 200 Video, Book, Article or Course, with title, source, link and reason
```

### 1.2 `GET /plans/{id}`, versions and revisions

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant DB as DynamoDB

    L->>API: GET plan, GET a version, or POST a revision
    API->>DB: Query the plan's partition
    DB-->>API: META, versions, ACTIVITY, PROGRESS and RESOURCES items
    API->>API: attach each topic's RESOURCES to its activity, in any version
    alt A revision keeps the topic
        API-->>L: the topic still shows its picks
    else A topic without picks
        API-->>L: resources null, the page shows Find free resources
    end
```

### 1.3 How the YouTube key is held

```mermaid
flowchart LR
    ENV[".env.youtube (git-ignored)"] -->|"1. TF_VAR, ephemeral"| TF["terraform apply"]
    TF -->|"2. api_key_wo (write-only)"| ID["AgentCore Identity provider youtube-search"]
    ID -->|"3. stores"| SM[("Secrets Manager secret")]
    GW["Gateway role"] -->|"4. GetResourceApiKey, GetSecretValue"| ID
    APP["App role"] -.->|"denied (least privilege)"| SM
    GW -->|"5. key query parameter"| YT["YouTube Data API"]
```

## 2. Features and how they behaved

- **Choose by ID from real results.** The model gets titles and sources, never a URL, and its
  schema's `id` is an enum of the IDs returned in this request. Code builds every URL from a
  checked ID. 24 of 24 topics got the model's own picks; none could invent a link.
- **An API key held by AgentCore Identity, sent as a query parameter.** The 5b pattern (GitHub,
  `Authorization` header) works the same with `credential_location = QUERY_PARAMETER` and
  `credential_parameter_name = "key"`. The app's request never contains the key.
- **Fixed parameters on an OpenAPI target.** One-value enums (`type=video`,
  `safeSearch=strict`, `part=snippet`, `relevanceLanguage=en`) and `maximum = 5` mean the
  Gateway refuses any other search, whoever asks.
- **Quotas as a design limit.** One YouTube search costs 100 of 10,000 daily units. On-demand
  searches, stored picks and a conditional counter at 80 keep the app inside it.
- **External text is untrusted.** YouTube's titles arrive HTML-escaped; unescaping before the
  safe-text check both fixed the display and closed a gap (an escaped `<script>` is now caught).

## 3. Walkthrough

1. **The app:** `./scripts/run-app.sh --cloud`, open a plan, click **Find free resources** on a
   topic, then reload: the picks come back with no new search.
2. **Langfuse:** the `resources.find` span: candidates per kind, picked IDs, source, videos, and
   the search words as content. The `gateway.call` spans show the three tools.
3. **DynamoDB:** the plan's `RESOURCES#<topic_id>` items and today's `QUOTA#youtube` item.
4. **The key:** `terraform state pull` shows `api_key` and `api_key_wo` empty for the
   `youtube` provider.

## 4. Measured

| Item | Result |
| --- | --- |
| Topics in the cloud | 24 of 24 picked by the model, 0 fallbacks, 0 failed searches |
| Kinds picked (second run) | 24 videos, 5 courses, 6 articles, 1 book |
| Request time | 2 to 4 s; a stored repeat under 1 s |
| Cost per topic | $0.0003 (Qwen) to $0.0026 (Haiku) |
| YouTube quota | about 2,700 of 10,000 units for the slice |
| Offline gates | 771 backend and 162 frontend tests at 100%, 23 browser tests, checkov 102/0, least privilege 42/42 |

## 5. What changes in production

- **Quota increase or caching across learners** if many learners use video search.
- **An editable, deeper course catalog** (5g), with links per topic, not per provider.
- **Learner feedback on picks** (hide, "helpful"), remembered by AgentCore Memory.
- **Guardrails on external text** (Slice 6), as well as the safe-text check.

## 6. Check your understanding

1. Why can the model not return a link that was not found? Name the two mechanisms.
2. Where does the YouTube key live, who may read it, and how do we know it is not in state?
3. Why are resources found on demand rather than when the plan is created?
4. What happens when YouTube is down but Open Library and Wikipedia answer?
5. Why did unescaping YouTube titles make the app safer, not just prettier?

## 7. Hands-on exercise

Create a generated plan for "Python programming" and find resources for two topics. Compare
the kinds you get with a Kubernetes plan, and explain the difference in books from Finding 2 of
the evidence.

## 8. What the next slice builds on

**5g, admin subjects as data:** curated subjects, and now the course catalog, move from code
into stored data edited by the admin.
