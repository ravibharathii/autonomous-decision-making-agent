# Slice 5c acceptance criteria (approved by the owner on 2026-11-22, defaults accepted)

The numbers marked *(D#)* are the approved defaults in `learning-brief.md` section 11.

## AC-01: A probe decides the catalog

- **The probe:** `backend/scripts/model_probe.py` runs each candidate *(D1)* with the owner's
  credentials, using:
  - one Converse call with one tool;
  - one Strands structured-output call.
- **It records:** pass or fail, latency and tokens.
- **The catalog:** only models that pass both calls go in `model_catalog.py`. The results table
  goes in the evidence.

## AC-02: The catalog and IAM agree

- **Each catalog entry** has:
  - model ID and invoke ID (profile or base ID);
  - label, provider and whether the weights are open;
  - region scope (geo or in-region);
  - price filters.
- **Terraform** grants the app role `bedrock:InvokeModel` on exactly the catalog's ARNs, plus
  `pricing:GetProducts`. A test keeps Terraform and the catalog equal.
- **Least privilege:** `verify-least-privilege.sh` makes one small call per catalog model
  (allowed) and one to Claude Sonnet (denied).

## AC-03: Live prices

- **The fetch:** the price service calls `pricing:GetProducts` (us-east-1, region code
  `us-east-2`) under both service codes, using each entry's filters.
- **What it keeps:** one standard on-demand input price and one output price per model
  *(D4)*, normalised to USD per million tokens.
- **Caching:** prices are cached 24 h in process. If the API fails, the last known prices are
  used, labelled with their date.
- **Unknown prices:** a model with no price is "price unknown", and sorts last.
- **Offline:** `--fake`, `--local` and the tests use a dated snapshot file and never call the
  API *(D5)*.

## AC-04: `GET /models`

It returns the catalog. Each model has:
- label, provider and open weights;
- input and output price per million tokens;
- estimated plan cost (8,000 input and 1,000 output tokens, *D3*);
- `prices_as_of`.

It is sorted by estimated plan cost, highest first, with unknown prices last. It marks the
default, Claude Haiku 4.5 *(D6)*.

## AC-05: A plan runs on its model

- **The request:** `POST /plans` accepts an optional `model_id`. It returns `422` if the ID is
  not in the catalog, and the default model is used if it is omitted.
- **One model per plan:** the explainer for creation and revisions, the next-activity chooser
  and the study log drafter for that plan all use the plan's model *(D2)*.
- **Failures:** any model failure keeps the existing labelled fallbacks.
- **Local modes:** in `--fake` and `--local`, the selection is stored, and the fake or Ollama
  agents are used. The plan says "fake mode" or "local model" *(D5)*.

## AC-06: The actual cost per plan

- **What is stored:** generation metadata stores `cost_usd`, from tokens × the model's prices,
  and `price_as_of` *(D7)*. Revisions store their own.
- **Where it shows:** the plan page shows the model, whether its weights are open, and the cost.
  Traces carry `plan.cost_usd`.
- **Older plans:** they show no cost.

## AC-07: UI

- **The dropdown:** on the plan form, ordered as `GET /models` returns it. Each option shows
  the label, provider, an "open weights" tag and the estimated cost per plan; the price date
  is shown below.
- **If models cannot load:** the dropdown shows only the default model, with a note.

## AC-08: Tests and modes

- **Coverage:** TDD with 100% backend and frontend coverage.
- **No network in tests:** the price parsing is tested on recorded Price List rows.
- **Offline gates:** `./scripts/verify-slice-05c.sh` passes.
- **Browser:** a journey picks a non-default model and sees it on the plan.
- **Cloud check:** one plan per catalog model, recording turns, citations, fallbacks, tokens
  and cost.

## Defaults (approved)

- D1 the candidate list as in the learning brief;
- D2 a model per plan;
- D3 sort by estimated plan cost;
- D4 standard on-demand prices, geo for `us.` profiles;
- D5 a price snapshot offline;
- D6 Claude Haiku 4.5 as the default;
- D7 show the actual cost.
