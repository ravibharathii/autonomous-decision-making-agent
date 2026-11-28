#!/usr/bin/env bash
# Slice 7 (AC-06): the acceptance journey against the hosted API, signed with your credentials
# like the local proxy. Cost: about $0.08 of Bedrock.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
url="$(terraform -chdir="$project_dir/infra/baseline" output -raw api_url)"
cd "$project_dir/backend"
exec uv run --quiet python scripts/deploy_check.py "$url"
