#!/usr/bin/env bash
# Write infra/baseline/backend.hcl from the bootstrap outputs (bucket name contains the account ID,
# so the file is git-ignored).
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
bucket="$(terraform -chdir="$project_dir/infra/bootstrap" output -raw state_bucket)"
region="$(terraform -chdir="$project_dir/infra/bootstrap" output -raw region)"

printf 'bucket = "%s"\nregion = "%s"\n' "$bucket" "$region" > "$project_dir/infra/baseline/backend.hcl"
echo "Wrote infra/baseline/backend.hcl"
