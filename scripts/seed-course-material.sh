#!/usr/bin/env bash
# Upload the sample course material through the admin API and start an ingestion (Slice 3b).
# The app must be running (./scripts/run-app.sh). In --cloud mode this writes to S3 and starts a
# Knowledge Base ingestion (Titan embedding tokens: a few cents at most for the samples).
# Versions that are already registered are skipped (HTTP 409).
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
samples="$project_dir/course-material/samples"
api="${API_URL:-http://127.0.0.1:8000}"

# shellcheck disable=SC1091
source "$project_dir/.env.admin"
# Pass the token in a header file, not on the command line, so it never shows in `ps`.
umask 077
header_file="$(mktemp)"
trap 'rm -f "$header_file"' EXIT
printf 'Authorization: Bearer %s\n' "$ADMIN_TOKEN" > "$header_file"

while IFS=$'\t' read -r subject file title url version; do
  [[ -z "$subject" || "$subject" == \#* ]] && continue
  status="$(curl -s -o /dev/null -w '%{http_code}' -H "@$header_file" \
    -F "title=$title" -F "official_url=$url" -F "version=$version" \
    -F "file=@$samples/$subject/$file;type=text/markdown" \
    "$api/admin/subjects/$subject/sources")"
  case "$status" in
    201) echo "registered  $subject  $title ($version)" ;;
    409) echo "unchanged   $subject  $title ($version)" ;;
    *) echo "FAILED ($status) $subject  $title" >&2; exit 1 ;;
  esac
done < "$samples/manifest.tsv"

curl -sf -X POST -H "@$header_file" "$api/admin/ingestions" | python3 -c \
  'import json, sys; job = json.load(sys.stdin); print("ingestion", job["job_id"], job["status"])'
echo "Watch the status on http://127.0.0.1:3000/admin (Refresh status)."
