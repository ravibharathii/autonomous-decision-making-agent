#!/usr/bin/env bash
# Every Slice 4a gate with no AWS calls or cost. The Slice 3c gates include every earlier gate:
# infrastructure checks (now with the plans-by-learner index), backend and frontend tests at 100%,
# browser journeys (now listing plans and recording progress) and traces in Langfuse. The local
# table setup they run adds the index to an existing DynamoDB Local table.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
./scripts/verify-slice-03c.sh
