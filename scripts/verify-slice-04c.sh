#!/usr/bin/env bash
# Every Slice 4c gate with no AWS calls or cost. The Slice 4b gates include every earlier gate:
# infrastructure checks (now with UpdateItem for the version pointer), backend and frontend tests
# at 100% (revision, what changed, versions on DynamoDB Local including a concurrent race),
# browser journeys (now revising, browsing history and a two-tab conflict) and traces in Langfuse.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
./scripts/verify-slice-04b.sh
