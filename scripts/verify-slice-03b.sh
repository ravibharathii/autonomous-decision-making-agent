#!/usr/bin/env bash
# Every Slice 3b gate with no AWS calls or cost. The Slice 3a gates already cover the whole app
# (infrastructure checks, backend and frontend tests, browser journeys including the admin page,
# traces in Langfuse); this adds syntax checks of the new scripts.
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
for script in scripts/run-app.sh scripts/init-admin.sh scripts/seed-course-material.sh \
  scripts/verify-least-privilege.sh; do
  bash -n "$script"
done
./scripts/verify-slice-03a.sh
