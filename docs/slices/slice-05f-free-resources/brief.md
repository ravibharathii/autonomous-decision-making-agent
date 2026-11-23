# Slice 5f brief: free learning resources for each topic

- **Status:** validated by the owner on 2026-11-22. Approved with D1 to D8.
- **Documents:**
  - `learning-brief.md` (approved);
  - `acceptance-criteria.md` (approved);
  - `test-plan.md`;
  - `implementation-evidence.md` and `learning-debrief.md`.

## Problem and user

- **User:** any learner with a plan, curated or generated.
- **The problem:** a plan says what to study but not where; generated subjects have no course
  material at all.
- **Outcome:** each topic can show up to three free resources (a video, a book, an article or a
  course), all real links from real searches, with a reason for each.

## Journey

- **Starts** when the learner clicks **Find free resources** on a topic.
- **Ends** when they see up to three picks, each with its kind, title, source, link and reason.
  The picks stay with the plan; the next click shows them at once.
- **Failure:** a search that fails leaves that kind out, noted. If every search fails, the topic
  says "Free resources are unavailable right now." and nothing is stored.

## Scope

**In scope:**
- **Tools:** `youtube_search` (Gateway OpenAPI target, AgentCore Identity key), `book_search`
  and `article_search` (tool Lambda), the course catalog (code).
- **Choice:** the resource picker on the plan's model, picks by ID, checked by code, labelled
  fallback.
- **Storage:** resources per plan and topic; a daily YouTube counter.
- **UI:** **Find free resources** and the resource list per topic.
- **Offline:** fixture results and a deterministic picker.

**Out of scope:**
- paid or affiliate resources;
- rating or hiding resources;
- refreshing picks before 30 days;
- an editable course catalog (5g);
- non-English resources.

## Where the data lives and moves

```mermaid
flowchart LR
    subgraph Browser
        UI["Topic: Find free resources"]
        RES["Picks: kind, title, source, link, reason"]
    end

    subgraph API["FastAPI on your machine"]
        EP["POST resources for a topic"]
        SR["Searches and course catalog (code)"]
        PK["Resource picker (the plan's model)"]
        CK["Checks (code)"]
    end

    subgraph AWS
        GW["AgentCore Gateway and Identity"]
        LM["Tool Lambda"]
        BR["Bedrock"]
        DDB[("DynamoDB: RESOURCES per topic, YouTube count")]
    end

    EXT["YouTube, Open Library, Wikipedia"]

    UI -->|"1. topic ID"| EP
    EP -->|"2. stored picks?"| DDB
    EP -->|"3. title and subject"| SR
    SR -->|"4. searches"| GW
    GW -->|"5. YouTube with the key, or the Lambda"| LM
    LM -->|"6. fixed URLs"| EXT
    GW -->|"6. YouTube"| EXT
    SR -->|"7. results with IDs"| PK
    PK <-->|"8. picks by ID"| BR
    PK -->|"9. picks"| CK
    CK -->|"10. store"| DDB
    EP -->|"11. picks"| RES
```

| Learner action | API call | What it does |
| --- | --- | --- |
| Find free resources for a topic | `POST /plans/{id}/topics/{topic_id}/resources` | Stored picks, or search, pick, check and store; `200`, or `503` if every search failed |
| Open the plan | `GET /plans/{id}` | Topics carry their stored resources |
| Revise the plan | `POST /plans/{id}/revisions` | Topics that stay keep their resources |

## Data ownership and persistence

- **On the plan:** `RESOURCES#<topic_id>` holds the picks (kind, ID, title, source, URL built by
  code, reason), how they were chosen (agent or fallback, model, tokens, cost) and when.
- **Lifetime:** owned by the plan's learner, kept as long as the plan.
- **Shared:** `QUOTA#youtube#<date>`, a counter with a time-to-live of two days.

## Risks

1. **YouTube's daily quota** (about 100 searches): on-demand use, stored picks and the 80-a-day
   guard bound it.
2. **Poor picks:** the model chooses among real results, but relevance is judgement; the reason
   is visible.
3. **Few courses:** the catalog covers common subjects only, and says nothing rather than guess.
4. **External text in prompts:** titles are untrusted data, checked and passed as data.
