#!/bin/sh
# Lambda entry point (Slice 7): the Lambda Web Adapter forwards each request to this server.
export PYTHONPATH=/var/task
exec python -m uvicorn study_planner_api.main:app --host 127.0.0.1 --port "${AWS_LWA_PORT:-8000}"
