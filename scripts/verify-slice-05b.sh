#!/usr/bin/env bash
# Every Slice 5b gate with no AWS calls or cost. The Slice 5a gates include every earlier gate:
# infrastructure checks (now the Identity API-key provider with a write-only key, the GitHub
# OpenAPI target with fixed paths, the gateway role's exact token permissions and DEBUG errors,
# and the policy check that rejects a stored api_key), backend tests at 100% (the study log's
# checks, drafter, state machine, DynamoDB transitions including a concurrent race, the API and a
# canary token), frontend tests at 100%, browser journeys (approve, discard, unsafe draft and
# note) and traces in Langfuse.
# Real AWS and GitHub, opt-in: ./scripts/verify-least-privilege.sh, ./scripts/cloud-study-log-check.sh
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
./scripts/verify-slice-05a.sh
