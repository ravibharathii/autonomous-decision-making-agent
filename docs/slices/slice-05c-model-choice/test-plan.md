# Slice 5c test plan

Work is test-first, with 100% backend and frontend coverage. No test calls AWS.

| Layer | What it proves | AC |
| --- | --- | --- |
| Unit: catalog | `model_catalog.json` loads; one default; IDs unique; estimated plan cost; sorting (highest first, unknown last) | AC-02, AC-04 |
| Infra | Terraform reads the same `model_catalog.json`; the app role's `InvokeModel` ARNs are exactly the catalog's (profiles, plus foundation models in their regions); `pricing:GetProducts`; no wildcard model | AC-02 |
| Unit: prices | Parse the recorded Price List rows (both service codes, `1K` and `1M` units); exactly one row per filter; 24 h cache; last-known prices on failure; snapshot offline; an unknown price | AC-03 |
| Unit: providers | One agent set per model, cached; fake and Ollama ignore the choice; Bedrock builds `BedrockModel(model_id=invoke ID)` | AC-05 |
| Contract | `GET /models`; `POST /plans` with a valid, an unknown and no `model_id`; the plan's model used by next activity, revision and study log; `cost_usd` and `price_as_of` | AC-04 to AC-06 |
| Integration | DynamoDB stores `model_id` and `cost_micro_usd`; older plans read without them | AC-05, AC-06 |
| Frontend | The dropdown order and labels; the open-weights tag; the price date; the fallback when models fail to load; the plan's model and cost | AC-07 |
| Browser | Pick a non-default model, create a plan, see it named on the plan | AC-08 |
| Cloud, opt-in | Least privilege: each catalog model allowed, Sonnet denied; one plan per model with turns, citations, fallbacks, tokens and cost | AC-02, AC-08 |
