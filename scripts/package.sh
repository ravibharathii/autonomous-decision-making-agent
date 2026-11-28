#!/usr/bin/env bash
# Slice 7 (D3): one zip for both the API on Lambda and the agents on AgentCore Runtime.
# Production dependencies only, from uv.lock, as Linux arm64 wheels for Python 3.13 (no Docker).
# Output: build/study-planner.zip. Lambda runs deploy/run.sh; the Runtime runs runtime_main.py.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
build="$project_dir/build"
bundle="$build/bundle"
rm -rf "$bundle" "$build/study-planner.zip"
mkdir -p "$bundle"
cd "$project_dir/backend"
uv export --frozen --no-dev --no-hashes --no-emit-project --no-header \
  --format requirements-txt -o "$build/requirements.txt" >/dev/null
uv pip install --quiet --target "$bundle" -r "$build/requirements.txt" \
  --python-platform aarch64-manylinux2014 --python-version 3.13 --only-binary=:all:
cp -R src/study_planner_api src/study_planner_tools "$bundle/"
cp deploy/runtime_main.py deploy/run.sh "$bundle/"
find "$bundle" -name "__pycache__" -type d -prune -exec rm -rf {} +
find "$bundle" -name "*.dist-info" -type d -prune -exec sh -c 'rm -f "$1"/RECORD' _ {} \;
# Fixed timestamps: the same sources make the same zip, so Terraform sees no change.
find "$bundle" -exec touch -t 202601010000 {} +
(cd "$bundle" && find . -type f | LC_ALL=C sort | zip -q -X -D "$build/study-planner.zip" -@)
du -sh "$bundle" "$build/study-planner.zip" | sed "s|$project_dir/||"
