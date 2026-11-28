#!/usr/bin/env bash
# Every Slice 4b gate with no AWS calls or cost. The Slice 4a gates include every earlier gate:
# infrastructure checks (now with the AgentCore Memory and its pay-per-use policy checks), backend
# and frontend tests at 100% (the decision rules, the Strands chooser against a scripted model,
# the memory adapters against a stubbed AgentCore client), browser journeys (now suggesting,
# reacting and forgetting, with the in-process memory) and traces in Langfuse.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
./scripts/verify-slice-04a.sh
