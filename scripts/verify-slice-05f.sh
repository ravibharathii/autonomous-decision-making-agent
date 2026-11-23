#!/usr/bin/env bash
# Every Slice 5f gate with no AWS calls or cost. The Slice 5e gates include every earlier gate:
# backend tests at 100% (the book and article tools, the app-only resource tools, safe links and
# the course catalog, the resource picker and its fallback, the YouTube daily count and
# RESOURCES items on DynamoDB Local, the API contract), infra tests and checkov (the YouTube
# target and key), frontend tests at 100% (the resources panel) and browser journeys.
# Real AWS, opt-in: ./scripts/cloud-resources-check.sh
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
./scripts/verify-slice-05e.sh
