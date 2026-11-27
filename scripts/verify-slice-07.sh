#!/usr/bin/env bash
# Every Slice 7 gate with no AWS calls or cost. The Slice 6b gates include every earlier gate:
# backend tests at 100% (the Runtime wire format, dispatch and client, the agents backend switch,
# the signing proxy, SigV4 trace export, the hosting Terraform), frontend tests, every e2e test,
# checkov, and the evaluation on fakes. Then the deployable zip is built and checked.
# Real AWS, opt-in: make deploy, then make deploy-check
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
./scripts/verify-slice-06b.sh
./scripts/package.sh
listing="$(mktemp)"
unzip -Z1 build/study-planner.zip > "$listing"  # a file, not a pipe: grep -q would SIGPIPE unzip
for required in run.sh runtime_main.py study_planner_api/main.py study_planner_tools/handler.py; do
  grep -qx "$required" "$listing" || { echo "missing from the bundle: $required"; exit 1; }
done
echo "bundle ok: run.sh, runtime_main.py, the API and its tools are in build/study-planner.zip"
