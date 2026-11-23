#!/usr/bin/env bash
# Every Slice 5e gate with no AWS calls or cost. The Slice 5d gates include every earlier gate:
# backend tests at 100% (subject input rules, the curriculum schema and code checks, one retry,
# the three generators, the explainer without tools, META.curriculum on DynamoDB Local, the API
# contract for typed subjects and their revisions), frontend tests at 100% (Another subject, the
# generated label, the refusal message) and browser journeys (a typed subject and a new goal, a
# forced retry, a refused subject).
# Real AWS, opt-in: ./scripts/cloud-curriculum-check.sh
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
./scripts/verify-slice-05d.sh
