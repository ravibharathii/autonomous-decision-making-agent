#!/usr/bin/env bash
# Slice 7: build the deployable zip and check the files Lambda and the Runtime start from are in
# it. Shared by verify-slice-07.sh and CI (Slice 7b), so both mean the same thing by "bundle ok".
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
./scripts/package.sh
listing="$(mktemp)"
unzip -Z1 build/study-planner.zip > "$listing"  # a file, not a pipe: grep -q would SIGPIPE unzip
for required in run.sh runtime_main.py study_planner_api/main.py study_planner_tools/handler.py; do
  grep -qx "$required" "$listing" || { echo "missing from the bundle: $required"; exit 1; }
done
echo "bundle ok: run.sh, runtime_main.py, the API and its tools are in build/study-planner.zip"
