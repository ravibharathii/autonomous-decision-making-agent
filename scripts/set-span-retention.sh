#!/usr/bin/env bash
# X-Ray creates the reserved `aws/spans` log group itself (with 30-day retention) when Transaction
# Search is enabled, so Terraform cannot own it. Enforce the 7-day retention of ADR 0003 here.
set -euo pipefail

region="${AWS_REGION:-us-east-2}"
group="aws/spans"

if [[ -z "$(aws logs describe-log-groups --region "$region" --log-group-name-prefix "$group" \
      --query "logGroups[?logGroupName=='$group'].logGroupName" --output text)" ]]; then
  echo "$group does not exist yet (X-Ray creates it once Transaction Search is active); rerun later."
  exit 0
fi
aws logs put-retention-policy --region "$region" --log-group-name "$group" --retention-in-days 7
echo "$group retention: $(aws logs describe-log-groups --region "$region" --log-group-name-prefix "$group" \
  --query "logGroups[0].retentionInDays" --output text) days"
