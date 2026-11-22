#!/usr/bin/env bash
# Every Slice 5a gate with no AWS calls or cost. The Slice 4c gates include every earlier gate:
# infrastructure checks (now the Gateway, its Lambda target and three roles, with the policy
# checks for gateways and Lambda), backend tests at 100% (now the tool Lambda package, MCP against
# an in-process server and over signed HTTP to a local server), frontend tests at 100%, browser
# journeys (now Recent AWS updates from the offline feed) and traces in Langfuse.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
./scripts/verify-slice-04c.sh
