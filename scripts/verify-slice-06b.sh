#!/usr/bin/env bash
# Every Slice 6b gate with no AWS calls or cost. The Slice 6a gates include every earlier gate:
# backend tests at 100% (the guardrail module, the input and output checks, the Terraform and
# the evaluation's guardrail lines), frontend tests at 100%, every e2e test (now a blocked goal on
# the fake guardrail in enforce mode), checkov, and the evaluation harness on fakes.
# Real AWS, opt-in: ./scripts/cloud-guardrail-check.sh, then ./scripts/run-evals.sh --model haiku
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
./scripts/verify-slice-06a.sh
