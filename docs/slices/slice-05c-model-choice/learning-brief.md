# Slice 5c learning brief: choose the model, most expensive first

- **Status:** approved by the owner on 2026-11-22, with the defaults D1 to D7.
- **Owner decisions, 2026-11-22:**
  - **Placement:** a model selector is its own slice, built before goal-shaped plans. Goal-shaped
    plans became 5d, and any subject became 5e.
  - **Which models:** a curated short list, including open-weight models.
  - **Prices:** read live from the AWS Price List API, and the dropdown is sorted by cost,
    highest first.
- **Builds on:**
  - Slice 2: the providers and the Converse API through Strands;
  - Slice 3a: Terraform and the least-privilege app role;
  - Slices 3c, 4b and 5b: the agents that will run on the chosen model.

## 1. What you will be able to do at the end

- **Pick the model for a plan** from a dropdown on the plan form, for example:

  | Model | Provider | Weights | Estimated plan cost |
  | --- | --- | --- | --- |
  | Claude Haiku 4.5 | Anthropic | proprietary | $0.019 |
  | Mistral Large 3 | Mistral AI | **open** | $0.008 |
  | Qwen3 235B | Qwen | **open** | $0.005 |
  | gpt-oss-120b | OpenAI | **open** | $0.002 |

  Each row shows the provider, whether the weights are open, and an **estimated cost per plan**
  from live prices. The default stays Claude Haiku 4.5. The numbers above are illustrations;
  the real ones come from the Price List API.
- **Use the plan's model everywhere.** The chosen model is stored with the plan. Explanations,
  the next activity, revisions and the study log draft for that plan all use it. Each plan
  shows its model and its actual cost.
- **Compare models.** Create the same plan on two models and compare the agent loop, citations,
  fallbacks, tokens and cost in the page and in Langfuse.
- **Explain the main ideas:**
  - what an inference profile is;
  - why a model needs its own IAM permission;
  - how Bedrock pricing is published in the Price List API;
  - why "supports Converse" is not the same as "can run our agent".

## 2. Features and concepts

### Models on Bedrock: base IDs and inference profiles

- **Two ways to invoke a model:**
  - by its base ID in one region, for example `openai.gpt-oss-120b-1:0`, which is
    `ON_DEMAND`;
  - through an **inference profile**, which can route across regions, for example
    `us.anthropic.claude-haiku-4-5-20251001-v1:0`;
  - some models allow only the profile.
- **What is available:** `aws bedrock list-foundation-models --region us-east-2` lists about
  80 text models today. Many have open weights, from OpenAI (gpt-oss), Qwen, Meta (Llama),
  DeepSeek, Mistral, Moonshot (Kimi), Z.AI (GLM), MiniMax and NVIDIA (Nemotron).
- **Open weights means** anyone may download and run the model, as you do with Ollama in
  `--local`. On Bedrock you pay per token instead, and AWS runs it.

### Converse support is not enough: our agents need tool use

Every model here answers Converse. But our agents need more:
- **plan explainer (3c, 5a):** tool use, for course search and What's New;
- **next activity (4b):** tool use, for the progress tool;
- **study log drafter (5b):** structured output, through Strands' output tool, which is also
  tool use.

The model cards do not settle it. Tool use through Converse is documented for Haiku 4.5, Nova 2
Lite and Llama 4 Maverick (not while streaming). For gpt-oss-120b and Qwen3 32B it is listed
only on the newer "mantle" endpoint, which does not offer Converse.

So the slice starts with a **capability probe**:
- for each candidate, one Converse call with a tiny tool, then one with Strands structured
  output;
- record pass or fail, latency and tokens;
- **only models that pass go in the list**.

The probe costs about $0.01 in total, and its results go in the evidence.

### The AWS Price List API (new in this slice)

- **What it is:** AWS publishes every price as JSON. The query API is `pricing:GetProducts`,
  served only from us-east-1, eu-central-1 and ap-south-1.
- **Where Bedrock prices are** (checked today, region code `us-east-2`), under two service
  codes:

  | Service code | Holds | Example |
  | --- | --- | --- |
  | `AmazonBedrock` | Amazon and open-weight models, priced per 1K tokens, in standard, flex, priority and batch tiers | DeepSeek v3.2: input $0.00062 per 1K, output $0.00168 per 1K (standard) |
  | `AmazonBedrockFoundationModels` | Marketplace models such as Claude, priced per 1M tokens, with geo and global prices | Claude Haiku 4.5 output: **$5.50 per 1M on a geo profile**, $5.00 on global |

- **A finding:** our `us.` Haiku profile is a **geo** profile, so its output costs $5.50, not
  the $5.00 we used in earlier estimates.
- **Matching a model to its prices is not automatic.** The price rows name models by display
  name (`"DeepSeek v3.2"`) and usage type (`USE2-deepseek.v3.2-input-tokens`), not by model ID.
  The curated list therefore holds, for each model, the filters that find its **standard,
  on-demand** input and output prices. A test checks that each one finds exactly one price.
- **Caching:** prices are read once at startup and cached for 24 hours. If the API fails, the
  last fetched prices are used, labelled "as of …". With none at all, a model shows "price
  unknown" and sorts last.
- **Cost:** the Price List API is free.

### Estimated cost per plan, and sorting

- **Why per plan:** sorting by the input price alone would mislead, because a plan uses about
  8,000 input and 1,000 output tokens (measured in 5a).
- **The estimate:** `8,000 × input price + 1,000 × output price` *(D3)*. The dropdown sorts by
  it, highest first.
- **After each plan:** the actual tokens times the same prices give the plan's real cost, shown
  next to its model.

### IAM: one permission per model

- **Today:** the app role may invoke **one** inference profile and its foundation model in its
  regions.
- **In 5c:** each model in the list adds its ARNs (profile, or foundation model in
  `us-east-2`). This is driven by a Terraform variable that a test keeps equal to the catalog.
- **Still denied:** a model outside the list, such as Claude Sonnet, stays denied, and
  `verify-least-privilege.sh` checks one call per listed model plus that denial.
- **Prices:** the app role also gains `pricing:GetProducts`. That action cannot be limited to a
  resource (it needs `Resource: "*"`). It reads only public price data.

## 3. Data flow

```mermaid
flowchart LR
    subgraph Browser
        UI["Plan form: model dropdown (cost, open weights)"]
        PLAN["Plan page: model and actual cost"]
    end

    subgraph API["FastAPI on your machine"]
        MODELS["GET /models: catalog and prices, sorted"]
        PRICES["Price cache: 24 h, last known prices"]
        EP["POST /plans with model_id"]
        AGENTS["Explainer, chooser, drafter: Strands on the plan's model"]
    end

    subgraph AWS
        PL["Price List API (us-east-1): pricing:GetProducts"]
        BR["Bedrock: the chosen model (IAM per model)"]
        DDB[("DynamoDB: plan with model_id and cost")]
    end

    UI -->|"1. load the dropdown"| MODELS
    MODELS --> PRICES
    PRICES -->|"2. at startup and every 24 h"| PL
    UI -->|"3. create a plan with model_id"| EP
    EP -->|"4. check model_id is in the catalog"| AGENTS
    AGENTS <-->|"5. Converse, tools as before"| BR
    EP -->|"6. store model_id, tokens, cost"| DDB
    EP -->|"7. plan"| PLAN
```

| Learner action | API call | What it does |
| --- | --- | --- |
| Opens the plan form | `GET /models` | Catalog entries with provider, open-weight flag, prices, estimated plan cost and price date, sorted by cost, highest first |
| Creates a plan | `POST /plans` with `model_id` | Uses that model, which must be in the catalog (otherwise `422`) |
| Next activity, revision, study log draft | the existing endpoints | Use the plan's stored model |
| Opens a plan | `GET /plans/{id}` | `generation` shows the model and its cost in USD |

## 4. API flow (draft)

### 4.1 `GET /models`

```mermaid
sequenceDiagram
    autonumber
    participant UI as Plan form
    participant API as API
    participant C as Price cache
    participant PL as Price List API

    UI->>API: GET /models
    API->>C: prices
    alt Cached and under 24 h old
        C-->>API: prices, fetched_at
    else Stale or empty
        C->>PL: GetProducts (AmazonBedrock and AmazonBedrockFoundationModels, region us-east-2, catalog filters)
        alt Answers
            PL-->>C: price rows
            C->>C: one standard input and output price per model
        else Fails
            C-->>API: last known prices, labelled as of a date (or none)
        end
    end
    API-->>UI: models sorted by estimated plan cost, highest first; unknown prices last
```

### 4.2 `POST /plans` with a model

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant AG as Explainer agent
    participant BR as Bedrock (chosen model)
    participant DB as DynamoDB

    L->>API: POST /plans {..., model_id}
    alt model_id is not in the catalog
        API-->>L: 422
    end
    API->>AG: build Strands BedrockModel(model_id)
    AG->>BR: Converse with tools (Slice 3c/5a loop)
    alt Model works
        BR-->>AG: turns, tool calls, answer
    else AccessDenied, throttling, tool error or schema failure
        AG-->>API: labelled baseline fallback (existing reasons)
    end
    API->>API: cost = tokens × prices for this model
    API->>DB: plan with generation.model_id, tokens, cost_usd
    API-->>L: 201 plan showing the model and its cost
```

## 5. Where it sits, and what we leave out

Left out of 5c:
- **per-request model choice for next activity or the study log:** they follow the plan's
  model;
- **automatic model routing,** such as using a cheaper model when possible;
- **model evaluation and quality scoring:** Slice 6;
- **batch, flex and priority tiers, and provisioned throughput:** standard on-demand only;
- **the mantle endpoint (OpenAI-compatible API):** we stay on Converse.

## 6. Alternatives and trade-offs

| Option | For | Against | Proposal |
| --- | --- | --- | --- |
| Live Price List API | Real, current prices; teaches the API | Needs per-model filters; one more IAM action, which cannot be scoped to a resource | **Use** (owner's choice) |
| Reviewed price table in config | Simple, no IAM | Goes stale | Kept only as the offline snapshot for `--fake` and `--local` |
| A curated list verified by a probe | Every model listed can run our agents | Needs a one-off probe (about $0.01) | **Use** (owner's choice) |
| `ListFoundationModels` at runtime | Always current | Many models would fail at tool use; IAM would need a wildcard | No |
| The model per plan | Coherent: the whole plan runs on one model; easy to compare | Changing the model means a new plan | **Use** *(D2)* |
| The model per request | Flexible | Mixed-model plans are hard to compare and cost | No |

## 7. Cost (ADR 0002)

| Item | Cost |
| --- | --- |
| The Price List API | free |
| The capability probe | about $0.01 once |
| Plans on other models | from about $0.002 (gpt-oss) to about $0.019 (Haiku geo) per plan, from the example prices |
| The cloud check: one plan per listed model | about $0.06 |
| Idle cost | none added |

The pay-per-use policy is unchanged: no new resource types, only IAM statements.

## 8. Security, privacy and failure modes

- **Validated on the server:** `model_id` comes from the browser, so the server accepts only
  catalog IDs. IAM is the second barrier.
- **Data residency:** a geo (`us.`) profile can route to us-east-1, us-east-2 and us-west-2.
  A base ID stays in us-east-2. The catalog shows which one each model uses.
- **Model terms:** some providers' models are billed through AWS Marketplace and need the
  account to accept terms on first use. The probe runs each model once, so you see any such
  step before the model joins the list.
- **Failures:**
  - **a model is throttled or errors:** the existing labelled fallbacks apply, and the
    reasons are recorded per model;
  - **the Price List API is down:** the last known prices are used, labelled; the app still
    works;
  - **a model is removed by AWS:** the probe and the least-privilege check fail, so we remove
    it from the list.
- **Traces:** every model call is already a `chat` span with the model ID and tokens. In 5c,
  `plan.cost_usd` is added on the plan span.

## 9. What to observe while we build

- **The raw Price List rows for one model:** usage type, the flex and priority tiers, geo and
  global, and why the filters are needed.
- **The probe results table:** which open-weight models handle Converse tool use.
- **Langfuse:** the same goal on two models, compared on turns, citations and cost.
- **IAM:** one statement listing each model's ARNs, and Sonnet still denied.

## 10. Read first

- [Supported foundation models in Amazon Bedrock (models at a glance)](https://docs.aws.amazon.com/bedrock/latest/userguide/models-supported.html)
- [Inference profiles](https://docs.aws.amazon.com/bedrock/latest/userguide/inference-profiles.html)
- [Use a tool to complete a model response (Converse tool use)](https://docs.aws.amazon.com/bedrock/latest/userguide/tool-use.html)
- [AWS Price List Query API](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/using-price-list-query-api.html)
- [Amazon Bedrock pricing](https://aws.amazon.com/bedrock/pricing/)

## 11. Decisions for the owner

| # | Question | Proposed default |
| --- | --- | --- |
| D1 | Candidate models for the probe | Claude Haiku 4.5, Amazon Nova 2 Lite, and open-weight models: gpt-oss-120b, gpt-oss-20b, Qwen3 235B, Qwen3 32B, Llama 4 Maverick, DeepSeek v3.2, Mistral Large 3, Kimi K2.5. Keep those that pass, aiming for 5 to 7 |
| D2 | Model per plan or per request | Per plan: next activity, revision and study log follow the plan's model |
| D3 | Sort key | Estimated cost per plan: 8,000 input and 1,000 output tokens, highest first |
| D4 | Price tier | Standard on-demand; geo price for `us.` profiles |
| D5 | `--fake` and `--local` | The dropdown shows the catalog with a dated price snapshot, and the selection is recorded. `--fake` still uses the fake agents, and `--local` the Ollama model, both labelled as such |
| D6 | Default model | Claude Haiku 4.5 (unchanged) |
| D7 | Show the actual cost per plan | Yes, from tokens × live prices, on the page and in the trace |
