#!/usr/bin/env bash
# Generate the local admin token into .env.admin (git-ignored, owner-only permissions). Idempotent.
# Until authentication (Slice 8) this token protects the /admin page and API.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
env_file="$project_dir/.env.admin"

if [[ -f "$env_file" ]]; then
  exit 0
fi
umask 077
printf 'ADMIN_TOKEN=%s\n' "$(openssl rand -hex 24)" > "$env_file"
echo "Wrote .env.admin (show the token with: grep ADMIN_TOKEN .env.admin)"
