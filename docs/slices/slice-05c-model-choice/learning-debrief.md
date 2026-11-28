# Slice 5c learning debrief: choose the model, most expensive first

`brief.md` shows where the data lives and moves, and who may do what. This section walks through
each call as measured on 2026-11-22.

## 1. What was built

### 1.1 `GET /models`

```mermaid
sequenceDiagram
    autonumber
    participant UI as Plan form
    participant API as API
    participant C as PriceListPrices (24 h cache)
    participant PL as Price List API (us-east-1)

    UI->>API: GET /models
    API->>C: prices()
    alt First call, or more than 24 h old
        loop 7 models x (input, output)
            C->>PL: GetProducts(ServiceCode, regionCode=us-east-2, model, usagetype)
            PL-->>C: exactly one row: USD per 1K (AmazonBedrock) or per 1M (FoundationModels)
        end
        alt A filter finds 0 or 2+ rows
            C->>C: that model is "price unknown" (logged model_price_missing)
        else GetProducts fails
            C->>C: keep the last prices and their date, or none
        end
    end
    API-->>UI: 7 models sorted by estimated plan cost, highest first, prices_as_of, runs_on
    Note over UI: The dropdown shows label · provider · open weights · ≈ $ per plan
```

Measured: the first call made 14 `GetProducts` calls in about 1.1 s; cached calls take
milliseconds. In `--fake` and `--local`, the dated snapshot is used instead, with no network.

### 1.2 `POST /plans` with a model

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant AF as AgentFactory
    participant EX as Explainer (Strands)
    participant BR as Bedrock: the chosen model
    participant DB as DynamoDB

    L->>API: POST /plans {..., model_id: "deepseek.v3.2"}
    alt model_id is not in model_catalog.json
        API-->>L: 422 "Model ... is not offered"
    end
    API->>AF: for_model("deepseek.v3.2")
    AF-->>API: explainer, chooser and drafter on BedrockModel(model_id), built once per process
    API->>EX: the Slice 3c/5a loop, unchanged
    EX->>BR: Converse with tools (IAM: InvokeCatalogModelsOnly)
    alt The agent answers within the limits
        BR-->>EX: turns, tool calls, answer
    else turn_limit, timeout or schema failure
        EX-->>API: labelled baseline (for example gpt-oss-120b, turn_limit, first run)
    end
    API->>API: cost = input x price_in + output x price_out (Bedrock runs only)
    API->>DB: META.model_id, generation.cost_micro_usd, price_as_of
    API-->>L: 201 plan: "Model: DeepSeek v3.2 (open weights) · $0.0092"
```

### 1.3 Later calls on the plan

```mermaid
sequenceDiagram
    autonumber
    actor L as Learner
    participant API as API
    participant AF as AgentFactory
    participant DB as DynamoDB

    L->>API: next-activity, revisions or study-logs on the plan
    API->>DB: get the plan (META.model_id)
    API->>AF: for_model(plan.model_id, or the default for plans before 5c)
    AF-->>API: the same model's chooser, explainer or drafter
    Note over API: Revisions are priced like plans, next activity and drafts are not priced in 5c
```

## 2. Features and how they behaved

- **Model catalog, inference profiles and IAM.**
  - **The source:** one JSON file feeds both the API and Terraform.
  - **The ARNs:** two models go through geo profiles, which need the profile plus the foundation
    model in 3 regions. Five are base models in us-east-2. That makes 13 ARNs in one statement.
  - **The proof:** least privilege made a 5-token call to each and denied Sonnet.
- **Tool use on open-weight models.**
  - **The docs:** they did not say. Tool use is listed only on the mantle endpoint for gpt-oss
    and Qwen.
  - **The probe:** all five open-weight candidates in the catalog handled Converse tool use and
    Strands structured output on bedrock-runtime.
  - **Not available:** Llama 4 Maverick is "Legacy" and refused to new accounts.
- **The Price List API.**
  - **Where prices are:** two service codes, with two units.
  - **How many rows:** up to 16 rows per model, across tiers (standard, flex, priority and
    batch), "mantle" duplicates, and geo versus global.
  - **How we find one:** the (display name, exact usage type) pair finds exactly one standard
    on-demand row.
  - **A correction:** Haiku on our `us.` profile is **$1.10 / $5.50** per million tokens, not
    the $1.00 / $5.00 we assumed in Slices 2 to 5b.
- **Model behaviour differs, visibly.**
  - **On the same goal:** Mistral finished in 2 turns and 6 s, Qwen used 4 turns and 16,000
    input tokens, and gpt-oss once wanted a fifth turn and fell back.
  - **Nova 2 Lite** cited 4 of 5 topics; the others cited 5 of 5.
  - **Costs** ranged from $0.0022 (gpt-oss) to $0.0233 (Haiku), about 10 times.

## 3. Walkthrough

1. **IAM → `study-planner-app` → `InvokeCatalogModelsOnly`:** the 13 ARNs. Compare them with
   `model_catalog.json`.
2. **`aws pricing get-products --region us-east-1 --service-code AmazonBedrock --filters
   Type=TERM_MATCH,Field=regionCode,Value=us-east-2
   Type=TERM_MATCH,Field=model,Value="DeepSeek v3.2"`:** every tier row. Find the one whose
   usage type is `USE2-deepseek.v3.2-input-tokens`.
3. **Bedrock console → Model catalog:** filter by provider and compare the "open weights"
   models with ours.
4. **`./scripts/run-app.sh --cloud`:** pick Qwen3 235B, then gpt-oss-120b, for the same goal,
   and compare the two plans' cost lines and Langfuse traces (turns and tokens).

## 4. Measured

| Item | Result |
| --- | --- |
| Probe | 9 of 10 candidates passed; about $0.01 |
| Least privilege | 40/40 |
| Prices | 14 rows, 7 of 7 models priced live and equal to the snapshot |
| Plans, one per model (second run) | 7 of 7 agent plans; $0.0022 to $0.0233; 6 to 27 s, except the first request (139 s, the open issue) |
| Slice Bedrock spend | probe about $0.01, two comparison runs about $0.13, Haiku timing runs about $0.05: about $0.19 in total |
| Offline gates | 576 backend and 132 frontend tests at 100%, 17 browser tests |

## 5. What changes in production

- **Routing by policy:** for example, a cheap open-weight model for drafts and a stronger one
  for planning, chosen by evaluation scores (Slice 6), not by the learner.
- **Cost attribution per request,** including failed agent runs, from the traces' token counts
  (Slice 6).
- **A deadline for every request** and spans before the planner. They are needed to find the
  first-request wait (open issue).
- **A scheduled price refresh** into a shared store, instead of each process calling the Price
  List API, and an alert when a model's price disappears.
- **Data residency choices per model:** global versus geo versus in-region.

## 6. Check your understanding

1. Why does Haiku need 4 ARNs in the policy, but DeepSeek only 1?
2. Why can the app not simply look up a model's price by its model ID?
3. What would break if the dropdown sorted by input price alone?
4. Why are fake-mode plans not priced, even though a model is selected?
5. What did the probe find that the model cards did not say?

## 7. Hands-on exercise

Add `qwen.qwen3-32b-v1:0`, which passed the probe:
1. Add its entry to `model_catalog.json`. Find its usage types with the `get-products` command
   from the walkthrough, filtered by `model="Qwen3 32B"`.
2. Run `uv run python scripts/refresh_price_snapshot.py`, then `make cloud-plan`. The plan
   shows one new ARN.
3. Run `make cloud-apply` and `./scripts/verify-least-privilege.sh`. There is one more PASS
   line.
4. Pick Qwen3 32B in the dropdown and compare it with Qwen3 235B.

## 8. What the next slice builds on

**5d, goal-shaped plans:** its focus picker uses Bedrock structured outputs. The probe showed
which catalog models support Strands structured output; 5d checks which also support native
`outputConfig`, and falls back for the others.
