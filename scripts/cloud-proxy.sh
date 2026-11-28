#!/usr/bin/env bash
# Slice 7 (D4): the local UI against the hosted API. Listens on localhost:8000, where the UI calls
# the API, and signs every request with your AWS credentials for the IAM-protected function URL.
# Then: cd frontend && npm run dev
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tf_output() { terraform -chdir="$project_dir/infra/baseline" output -raw "$1"; }
url="$(tf_output api_url)"
cd "$project_dir/backend"
exec uv run --quiet python -m study_planner_infra.signing_proxy "$url" --port "${PORT:-8000}"
