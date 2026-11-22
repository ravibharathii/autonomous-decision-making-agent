# Slice 5c brief: choose the model, most expensive first

- **Status:** validated by the owner on 2026-11-22, in the browser, in cloud mode.
- **Documents:**
  - `learning-brief.md` (approved 2026-11-22);
  - `acceptance-criteria.md` (approved 2026-11-22);
  - `test-plan.md`;
  - `implementation-evidence.md` (the probe, prices and build);
  - `learning-debrief.md`, with a sequence diagram for each endpoint.

## Problem and user

- **User:** the owner, as a learner, who wants to compare models, including open-weight ones,
  on the same journey and see what each costs.
- **Outcome:** a dropdown of verified models sorted by estimated plan cost (live prices,
  highest first). A plan runs entirely on the chosen model and shows its actual cost.

## Journey

- **Starts** when the plan form loads its models.
- **Ends** when the plan shows "Model: Qwen3 235B (open weights) · $0.0049", and its next
  activity, revisions and study log use the same model.

## Scope

**In scope:**
- **Probe:** a capability probe of the candidate models, run once and recorded.
- **Catalog:** a curated catalog in code (ID, label, provider, open weights, invoke ID, price
  filters), with Terraform IAM per model kept equal to the catalog by a test.
- **Prices:** `GET /models` with live Price List prices (24 h cache, last known prices,
  offline snapshot).
- **Choice:** `model_id` on `POST /plans`, stored with the plan and used by every agent for
  that plan.
- **Cost:** the actual cost per plan (tokens × prices).
- **UI:** the dropdown and the plan's model and cost.

**Out of scope:**
- automatic routing;
- quality evaluation (Slice 6);
- batch, flex and priority tiers;
- the mantle endpoint;
- a model per request.

## Where the data lives and moves

```mermaid
flowchart LR
    subgraph Browser
        UI["Plan form: model dropdown"]
        PLAN["Plan page: model and cost"]
    end

    subgraph API["FastAPI on your machine"]
        MODELS["GET /models"]
        PRICES["Price cache (24 h)"]
        EP["POST /plans {model_id}"]
        AGENTS["Agents on the plan's model"]
    end

    subgraph AWS
        PL["Price List API, us-east-1"]
        BR["Bedrock models (IAM per model)"]
        DDB[("DynamoDB: plan.model_id, cost")]
    end

    UI -->|"1. list models"| MODELS
    MODELS --> PRICES
    PRICES -->|"2. GetProducts"| PL
    UI -->|"3. create the plan with a model"| EP
    EP --> AGENTS
    AGENTS <-->|"4. Converse with tools"| BR
    EP -->|"5. store model and cost"| DDB
    EP -->|"6. plan"| PLAN
```

| Learner action | API call | What it does |
| --- | --- | --- |
| Opens the form | `GET /models` | Sorted catalog with prices, estimated plan cost and the price date |
| Creates a plan | `POST /plans` `{model_id}` | Runs on that model; `422` if it is not in the catalog |
| Next activity, revise, study log | existing endpoints | Use the plan's model |
| Opens a plan | `GET /plans/{id}` | Model and `cost_usd` |

## Who may do what after 5c

| Role | Adds | Still denied |
| --- | --- | --- |
| `study-planner-app` | `bedrock:InvokeModel` on each catalog model's ARNs; `pricing:GetProducts` (`Resource: "*"`, public prices) | any model outside the catalog (for example Sonnet) |
| others | nothing | unchanged |

## Data ownership and persistence

- **On the plan:** each version's generation metadata gains `cost_usd` and `price_as_of`.
  `model_id` is already stored, and the plan's model is the version 1 model.
- **Prices:** kept in process only; nothing is stored in DynamoDB.

## Risks

1. **Few open-weight models handle tool use through Converse.** The probe decides; the list may
   be shorter than hoped.
2. **Price filters break when AWS renames usage types.** A unit test plus a startup check flag a
   model with no price, which then shows "price unknown".
3. **Some models do worse at our agent loop** (citations, fallbacks). That is visible and
   comparable, which is the point; it is not a defect.
4. **Marketplace terms on first use of a model.** These are surfaced by the probe.

## Measured (2026-11-22)

- **Probe:** 9 of 10 candidates passed. Llama 4 Maverick is Legacy.
- **Catalog:** 7 models, 5 with open weights. Least privilege is 40/40.
- **One plan per model:** all agent plans, from $0.0022 (gpt-oss-120b) to $0.0233 (Claude
  Haiku 4.5).
- **Open issue:** the first plan of a fresh process sometimes waits 74 to 146 s outside the
  planner (see the evidence).
- **Offline gates:** `./scripts/verify-slice-05c.sh` exit 0 (576 backend and 132 frontend tests
  at 100%, 17 Chromium tests).

## How to run

```bash
./scripts/run-app.sh                 # the dropdown with the price snapshot; fake agents
./scripts/run-app.sh --cloud         # live prices; plans run on the chosen Bedrock model
./scripts/verify-slice-05c.sh        # offline gates
./scripts/cloud-model-check.sh       # one plan per model, about $0.06
```
