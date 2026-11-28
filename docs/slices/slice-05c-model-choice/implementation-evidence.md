# Slice 5c implementation evidence

## Step 0: the capability probe (AC-01), 2026-11-22

`uv run python scripts/model_probe.py`, run with the owner's credentials in us-east-2. Each model
had to pass both checks:
- **tool use:** one Converse call with one tool, then the answer after the tool result;
- **structured output:** the Strands `structured_output_model` path the agents use.

Total cost: about $0.01.

| Model (invoke ID) | Tool use | Structured | Tool-use round trip | Tokens in/out | Pass |
| --- | --- | --- | --- | --- | --- |
| `us.anthropic.claude-haiku-4-5-20251001-v1:0` | yes | yes | 1,157 ms | 1,282/79 | yes |
| `us.amazon.nova-2-lite-v1:0` | yes | yes | 1,122 ms | 1,956/41 | yes |
| `openai.gpt-oss-120b-1:0` | yes | yes | 690 ms | 392/68 | yes |
| `openai.gpt-oss-20b-1:0` | yes | yes | 706 ms | 395/64 | yes |
| `qwen.qwen3-235b-a22b-2507-v1:0` | yes | yes | 955 ms | 427/35 | yes |
| `qwen.qwen3-32b-v1:0` | yes | yes | 518 ms | 435/35 | yes |
| `us.meta.llama4-maverick-17b-instruct-v1:0` | — | — | — | — | **no**: "Access denied. This Model is marked by provider as Legacy" (new accounts cannot use it) |
| `deepseek.v3.2` | yes | yes | 4,813 ms | 780/79 | yes |
| `mistral.mistral-large-3-675b-instruct` | yes | yes | 822 ms | 242/46 | yes |
| `moonshotai.kimi-k2.5` | yes | yes | 964 ms | 231/32 | yes |

**What we learned:**
- The model cards list Converse tool use for gpt-oss and Qwen only on the mantle endpoint. In
  practice, all of the open-weight models above handled Converse tool use on bedrock-runtime.
- **Catalog chosen (7):** Haiku 4.5, Nova 2 Lite, Mistral Large 3, Kimi K2.5, DeepSeek v3.2,
  Qwen3 235B and gpt-oss-120b. Five of them have open weights.
- gpt-oss-20b and Qwen3 32B also passed. They are left out as smaller siblings of listed models,
  and each can be added with one catalog entry.

## Step 0b: Price List rows (AC-03), 2026-11-22

`aws pricing get-products --region us-east-1 --service-code <code> --filters
regionCode=us-east-2` returned 920 `AmazonBedrock` products and 572
`AmazonBedrockFoundationModels` products.
- **Each model has up to 16 input and output rows:** standard, flex, priority and batch tiers,
  "mantle" duplicates, cross-region global, and geo.
- **What identifies the standard on-demand price:** the pair (`model` display name, exact
  `usagetype`). The geo Haiku rows are `USE2-MP:USE2_InputTokenCount-Units` and
  `USE2-MP:USE2_OutputTokenCount-Units`.
- **Units differ:** `AmazonBedrock` is per `1K tokens`, `AmazonBedrockFoundationModels` per
  `1M tokens`.

| Model | Input $/1M | Output $/1M | Estimated plan (8K in, 1K out) |
| --- | --- | --- | --- |
| Claude Haiku 4.5 (geo `us.`) | 1.10 | 5.50 | $0.0143 |
| Kimi K2.5 | 0.60 | 3.00 | $0.0078 |
| DeepSeek v3.2 | 0.62 | 1.85 | $0.0068 |
| Mistral Large 3 | 0.50 | 1.50 | $0.0055 |
| Nova 2 Lite (in-region rows for the geo profile) | 0.33 | 2.75 | $0.0054 |
| Qwen3 235B A22B 2507 | 0.22 | 0.88 | $0.0026 |
| gpt-oss-120b | 0.15 | 0.60 | $0.0018 |

**Correction to earlier estimates:** Haiku on the geo profile costs $1.10 and $5.50 per million
tokens. Slices 2 to 5b used the global prices, $1.00 and $5.00.

**Both geo profiles route to** us-east-1, us-east-2 and us-west-2 (`get-inference-profile`).

## The build (2026-11-22), test-first

### What was built

| Layer | Files |
| --- | --- |
| Catalog | `model_catalog.json`, the single source: 7 models, each with its invoke ID, foundation model, regions and Price List filters |
| Prices | `model_catalog.py`: `PriceListPrices` (GetProducts, 14 filtered calls, 24 h cache, last known prices, unit normalisation with `Decimal`), `SnapshotPrices`, `priced_models` (highest estimated plan first, unknown last), `plan_cost_micro_usd` |
| Snapshot | `model_prices_snapshot.json` (2026-11-22), with `scripts/refresh_price_snapshot.py` to refresh it from the live API |
| IAM | `infra/baseline/models.tf` reads the same JSON. The app role's `InvokeCatalogModelsOnly` lists 13 ARNs; `ReadPublicPricesOnly` grants `pricing:GetProducts`. The three single-model variables are removed |
| Agents | `providers.AgentFactory`: one explainer, chooser and drafter set per Bedrock model, built once; fake and Ollama run their own model |
| Domain and storage | `StudyPlan.model_id` (in META); `GenerationMetadata.cost_micro_usd` and `price_as_of` per version |
| API | `GET /models`; `POST /plans` accepts `model_id` (`422` if not in the catalog); next activity, revisions and the study log run on the plan's model; `generation.cost_usd` is priced only for Bedrock runs |
| UI | `model-picker.tsx` (dropdown, notes, `ModelLine`); `page.tsx` sends `model_id` |
| Scripts | `verify-slice-05c.sh`, `cloud-model-check.sh`; catalog checks in `verify-least-privilege.sh`; `run-app.sh --cloud` sets `PRICES_BACKEND=aws` |

### Acceptance criteria and their proof

| AC | Proof |
| --- | --- |
| AC-01 Probe | `backend/scripts/model_probe.py`; results table in step 0 |
| AC-02 Catalog and IAM | `tests/infra/test_model_terraform.py` (same file, profiles and regions, no wildcard model, the pricing statement); least privilege 40/40 (each catalog model allowed, Sonnet denied, the admin role denied a catalog model) |
| AC-03 Live prices | `tests/unit/test_model_catalog.py` on the 14 recorded Price List rows: units, one row per filter, cache, last known prices, unknown prices, snapshot equal to the live rows. Live: `refresh_price_snapshot.py` found 7 of 7 |
| AC-04 `GET /models` | Contract test: the order, the open-weights count, the default, the price date, `runs_on` |
| AC-05 A plan on its model | Contract tests: chosen, default, unknown (`422`); next activity, revision and study log each ask for the plan's model; older plans use the default. Storage tests on DynamoDB Local |
| AC-06 Cost | Contract test: $0.006624 = 7,700 × 0.62 + 1,000 × 1.85; fake runs are not priced; revisions are priced |
| AC-07 UI | `tests/model-picker.test.tsx`, `tests/model-picker-failure.test.tsx`, page tests including the StrictMode double-load race |
| AC-08 Modes and the cloud | `verify-slice-05c.sh`; the `e2e/model-choice.spec.ts` journey; `cloud-model-check.sh` (below) |

### Commands and results

| Command | Result |
| --- | --- |
| `./scripts/verify-slice-05c.sh` | exit 0. Checkov 93 passed and 0 failed; ruff and strict mypy clean; **576 backend tests, 100%**; 0 npm vulnerabilities; **132 frontend tests, 100%** on all four measures; build; **17 Chromium tests**; Langfuse trace check |
| `./scripts/verify-least-privilege.sh` | exit 0, **40/40** (31 before) |
| `make cloud-apply` | 1 change: the app role policy, with 13 model ARNs and `pricing:GetProducts` |
| `./scripts/cloud-model-check.sh` (second run, 15:00) | see below |

**One plan per model.** The goal was "Learn AgentCore Gateway and deploy an agent", 180
minutes a week for 4 weeks, as the app role, with live prices.

| Model | Source | Searches | Turns | Cited topics | Tokens in/out | Request | Actual cost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Claude Haiku 4.5 | agent | 3 | 3 | 5/5 | 13,603/1,510 | 139 s (see the open issue) | $0.0233 |
| Kimi K2.5 | agent | 3 | 3 | 5/5 | 8,263/571 | 13 s | $0.0067 |
| DeepSeek v3.2 | agent | 2 | 4 | 5/5 | 12,736/730 | 27 s | $0.0092 |
| Mistral Large 3 | agent | 3 | 2 | 5/5 | 6,810/665 | 6 s | $0.0044 |
| Nova 2 Lite | agent | 3 | 3 | 4/5 | 12,993/602 | 7 s | $0.0059 |
| Qwen3 235B | agent | 3 | 4 | 5/5 | 16,267/813 | 14 s | $0.0043 |
| gpt-oss-120b | agent | 3 | 4 | 5/5 | 9,910/1,193 | 6 s | $0.0022 |

- **The first run (14:36) differed in two plans:**
  - gpt-oss-120b fell back with `turn_limit`: it asked for a fifth model turn;
  - Haiku fell back with `timeout` after the 90 s planner limit.
- **Estimates against actuals:** the estimate assumes 8,000 input tokens, but Haiku and
  Qwen used 13,000 to 16,000. The order of estimated cost holds, and the estimate is a guide,
  not a quote.

### Defects found and fixed

1. **The model choice could be undone.** In Next.js development mode, React runs effects twice,
   so the model list loaded twice, and the second load reset the selection to the default. The
   Playwright suite showed it.
   - **Fix:** the page applies the default only while nothing is chosen
     (`setModelId(current => current || defaultModelId(list))`).
   - **Test:** a page test under `StrictMode` fails without the fix.
2. **The pricing units differ.** `AmazonBedrock` prices per 1K tokens and
   `AmazonBedrockFoundationModels` per 1M. The prices are normalised with `Decimal`, so that
   $0.00015 per 1K is exactly $0.15 per 1M, not 0.15000000000000002.
3. **Test-only:** the plan-form test counted every `<option>` on the page; it is now scoped to
   the subject dropdown.
4. **Test-only, this Vitest version:** a mock that is `mockReset()` in `beforeEach` and then
   made to fail is reported as a test failure, even though the component's `catch` ran (proven
   with a log line). That test now lives in its own file without the reset.

### Open issue (not fixed in 5c)

**The first plan of a fresh API process sometimes waits 74 to 146 s outside the planner.**
- **Seen in three runs:** at 14:36 and 14:44 (236 s in total, the planner stopped at its 90 s
  limit) and at 15:00 (139 s in total, 65 s of it in the planner).
- **Later plans in the same process were fast.**
- **Not reproduced** in three other fresh processes (6.8 s, 9.5 s and 5.1 s), with or without
  `GET /models` first.
- **Ruled out:** Haiku itself, the price lookup and tracing.
- **The gap:** no request deadline bounds the whole request.
- **Proposed for Slice 6:** a deadline per request, plus spans around every step before the
  planner, so the wait can be located.

### Known limitations

- **A failed agent run has no cost.** A fallback plan has no tokens, so its cost is unknown,
  though the model was billed for the turns it used. Cost attribution is for Slice 6.
- **Estimates:** the per-plan estimate uses a fixed 8,000 / 1,000 token mix.
- **Geo profiles route across three US regions.** The base models stay in us-east-2.
- **`pricing:GetProducts` is on `Resource: "*"`,** because the action has no resources. It
  reads public prices only.
