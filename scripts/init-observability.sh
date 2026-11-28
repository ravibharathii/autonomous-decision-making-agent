#!/usr/bin/env bash
# Generate local-only Langfuse secrets into .env.observability (git-ignored). Idempotent: an existing
# file is kept, so the Langfuse database and its API keys stay consistent across restarts.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
env_file="$project_dir/.env.observability"

if [[ -f "$env_file" ]]; then
  echo "Using existing .env.observability"
  exit 0
fi

hex() { openssl rand -hex "$1"; }
public_key="pk-lf-$(hex 16)"
secret_key="sk-lf-$(hex 16)"

umask 077
cat > "$env_file" <<EOF
LANGFUSE_NEXTAUTH_SECRET=$(hex 32)
LANGFUSE_SALT=$(hex 32)
LANGFUSE_ENCRYPTION_KEY=$(hex 32)
LANGFUSE_POSTGRES_PASSWORD=$(hex 16)
LANGFUSE_CLICKHOUSE_PASSWORD=$(hex 16)
LANGFUSE_MINIO_PASSWORD=$(hex 16)
LANGFUSE_REDIS_PASSWORD=$(hex 16)
LANGFUSE_OWNER_PASSWORD=$(hex 12)
LANGFUSE_PUBLIC_KEY=$public_key
LANGFUSE_SECRET_KEY=$secret_key
LANGFUSE_OTLP_AUTH=$(printf '%s:%s' "$public_key" "$secret_key" | base64 | tr -d '\n')
EOF
echo "Wrote .env.observability (Langfuse login: owner@study-planner.local, password inside the file)"
