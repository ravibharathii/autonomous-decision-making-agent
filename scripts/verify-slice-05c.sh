#!/usr/bin/env bash
# Every Slice 5c gate with no AWS calls or cost. The Slice 5b gates include every earlier gate:
# infrastructure checks (now the app role's InvokeModel ARNs built from model_catalog.json and
# pricing:GetProducts), backend tests at 100% (the catalog, price parsing on recorded Price List
# rows, the 24 h cache and last-known prices, one agent set per model, plans storing their model
# and cost), frontend tests at 100% (the model dropdown and the plan's model line) and browser
# journeys (picking an open-weight model).
# Real AWS, opt-in: ./scripts/verify-least-privilege.sh, ./scripts/cloud-model-check.sh,
# backend/scripts/model_probe.py, backend/scripts/refresh_price_snapshot.py
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
./scripts/verify-slice-05b.sh
