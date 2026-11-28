#!/usr/bin/env bash
# Every Slice 3c gate with no AWS calls or cost. The agent loop runs against a scripted Strands
# model in the backend tests and the fake explainer in the browser tests; the Slice 3b gates
# (which include all Slice 3a gates) cover the rest of the app.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
./scripts/verify-slice-03b.sh
