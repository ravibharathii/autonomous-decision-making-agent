#!/usr/bin/env bash
# Every Slice 5d gate with no AWS calls or cost. The Slice 5c gates include every earlier gate:
# backend tests at 100% (the branching curriculum, the path builder, the three focus pickers and
# their fallbacks, topics and focus stored per version on DynamoDB Local, revisions that move the
# path), frontend tests at 100% (the focus line, plan titles, topics added and removed) and browser
# journeys (a Gateway goal, then a Memory goal in a revision).
# Real AWS, opt-in: ./scripts/cloud-goal-check.sh, backend/scripts/model_probe.py --native
set -euo pipefail

project_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_dir"
./scripts/verify-slice-05c.sh
