#!/usr/bin/env bash
# Every Slice 6a gate with no AWS calls or cost. The Slice 5f gates include every earlier gate
# (backend tests at 100%, now with the evaluation package: datasets, checks, the judge, the
# thresholds, reports and the command). Then the harness itself runs end to end on fakes.
# Real AWS, opt-in: ./scripts/run-evals.sh --model haiku (and --model qwen)
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
./scripts/verify-slice-05f.sh
results="$(mktemp -d)"
./scripts/run-evals.sh --fake --results-dir "$results" | tail -3
test -n "$(ls "$results"/*.json)"
