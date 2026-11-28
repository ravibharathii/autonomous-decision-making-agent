"""Fail a Terraform plan that would create infrastructure costing money while idle (ADR 0002).

Usage: python -m study_planner_infra.allowlist [--ci] plan.json   (from `terraform show -json`)

With --ci (Slice 7b, D7), a plan may not create, change or delete a credential provider: CI holds
no third-party key, only a placeholder that is never sent while the provider is unchanged.
It may not delete or replace a resource that holds data or protects it either (PROTECTED): a
misread refresh in CI once planned to drop a bucket's public access block. Those stay reviewed
runs from the owner's machine.
"""

import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

ALLOWED = frozenset(
    {
        "aws_s3_bucket",
        "aws_s3_bucket_versioning",
        "aws_s3_bucket_server_side_encryption_configuration",
        "aws_s3_bucket_public_access_block",
        "aws_s3_bucket_lifecycle_configuration",
        "aws_s3_bucket_policy",
        "aws_dynamodb_table",
        "aws_iam_role",
        "aws_iam_role_policy",
        "aws_budgets_budget",
        "aws_cloudwatch_log_group",
        "aws_cloudwatch_log_resource_policy",
        "aws_xray_trace_segment_destination",
        "aws_xray_indexing_rule",
        "aws_s3vectors_vector_bucket",
        "aws_s3vectors_index",
        "aws_bedrockagent_knowledge_base",
        "aws_bedrockagent_data_source",
        "aws_bedrockagentcore_memory",
        "aws_bedrockagentcore_memory_strategy",
        "aws_bedrockagentcore_gateway",
        "aws_bedrockagentcore_gateway_target",
        "aws_lambda_function",
        "aws_bedrockagentcore_api_key_credential_provider",
        "aws_bedrock_guardrail",  # Slice 6b: billed per check, nothing idle
        "aws_bedrock_guardrail_version",
        "aws_lambda_function_url",  # Slice 7: billed through the function's requests
        "aws_bedrockagentcore_agent_runtime",  # per active second; idle sessions end
        "aws_s3_object",  # the deploy artifact: storage only
    }
)

BANNED = {
    "aws_nat_gateway": "hourly charge while idle",
    "aws_opensearchserverless_collection": "minimum capacity billed while idle",
    "aws_instance": "hourly charge while running",
    "aws_db_instance": "hourly charge while running",
    "aws_rds_cluster": "hourly charge while running",
    "aws_elasticache_cluster": "hourly charge while running",
    "aws_lb": "hourly charge while idle",
    "aws_eip": "hourly charge for public IPv4",
    "aws_kms_key": "monthly charge per key",
    "aws_cloudwatch_dashboard": "monthly charge per dashboard",
    "aws_cloudwatch_metric_alarm": "monthly charge per alarm beyond the free tier",
    "aws_lambda_provisioned_concurrency_config": "hourly charge while idle",
}


def _dynamodb(after: dict[str, Any]) -> str | None:
    if after.get("billing_mode") != "PAY_PER_REQUEST":
        return "DynamoDB tables must use PAY_PER_REQUEST billing"
    return None


def _log_group(after: dict[str, Any]) -> str | None:
    if not 1 <= int(after.get("retention_in_days") or 0) <= 7:
        return "log groups must keep data for 1 to 7 days"
    return None


def _knowledge_base(after: dict[str, Any]) -> str | None:
    def first_type(block: str) -> str | None:
        items = after.get(block) or [{}]
        kind: str | None = items[0].get("type")
        return kind

    if first_type("knowledge_base_configuration") != "VECTOR" or (
        first_type("storage_configuration") != "S3_VECTORS"
    ):
        return "knowledge bases must be VECTOR type stored in S3_VECTORS (ADR 0002)"
    return None


def _memory(after: dict[str, Any]) -> str | None:
    if int(after.get("event_expiry_duration") or 0) > 30:
        return "memory events must expire within 30 days"
    if after.get("memory_execution_role_arn"):
        return "memory must not run models in our account (no execution role)"
    return None


def _memory_strategy(after: dict[str, Any]) -> str | None:
    if after.get("type") == "CUSTOM":
        return "memory strategies must be built in (custom ones bill model use)"
    return None


def _gateway(after: dict[str, Any]) -> str | None:
    if after.get("authorizer_type") not in ("AWS_IAM", "CUSTOM_JWT"):
        return "gateways must authorize callers (AWS_IAM or CUSTOM_JWT)"
    return None


def _api_key_provider(after: dict[str, Any]) -> str | None:
    if after.get("api_key"):
        return (
            "API keys must be set with the write-only api_key_wo, never api_key"
            " (it is kept in state)"
        )
    return None


SETTING_CHECKS: dict[str, Callable[[dict[str, Any]], str | None]] = {
    "aws_dynamodb_table": _dynamodb,
    "aws_cloudwatch_log_group": _log_group,
    "aws_bedrockagent_knowledge_base": _knowledge_base,
    "aws_bedrockagentcore_memory": _memory,
    "aws_bedrockagentcore_memory_strategy": _memory_strategy,
    "aws_bedrockagentcore_gateway": _gateway,
    "aws_bedrockagentcore_api_key_credential_provider": _api_key_provider,
}


KEY_PROVIDER = "aws_bedrockagentcore_api_key_credential_provider"

PROTECTED = frozenset(
    {
        "aws_s3_bucket",
        "aws_s3_bucket_policy",
        "aws_s3_bucket_public_access_block",
        "aws_s3_bucket_server_side_encryption_configuration",
        "aws_s3_bucket_versioning",
        "aws_dynamodb_table",
        "aws_s3vectors_vector_bucket",
        "aws_s3vectors_index",
        "aws_bedrockagent_knowledge_base",
        "aws_bedrockagentcore_memory",
    }
)


def check_plan(plan: dict[str, Any], ci: bool = False) -> list[str]:
    """Return one message per resource that breaks the pay-per-use policy (and, in CI, D7)."""
    violations: list[str] = []
    for item in plan.get("resource_changes", []):
        actions = item["change"]["actions"]
        if ci and item["type"] == KEY_PROVIDER and actions != ["no-op"]:
            violations.append(
                f"{item['address']}: credential providers change only from the owner's machine"
                " (make cloud-apply with the .env files), never in CI"
            )
            continue
        if ci and item["type"] in PROTECTED and "delete" in actions:
            violations.append(
                f"{item['address']}: CI never deletes or replaces data or its protection"
                f" ({' then '.join(actions)}); run it from the owner's machine after review"
            )
            continue
        if item["mode"] != "managed" or actions in (["delete"], ["no-op"]):
            continue
        address, resource_type = item["address"], item["type"]
        if resource_type in BANNED:
            violations.append(f"{address}: {resource_type} is banned ({BANNED[resource_type]})")
        elif resource_type not in ALLOWED:
            violations.append(f"{address}: {resource_type} is not on the pay-per-use allow-list")
        elif resource_type in SETTING_CHECKS:
            message = SETTING_CHECKS[resource_type](item["change"]["after"] or {})
            if message:
                violations.append(f"{address}: {message}")
    return violations


def main(argv: Sequence[str]) -> int:
    """Check each plan file and return a process exit code."""
    ci = "--ci" in argv
    paths = [arg for arg in argv if arg != "--ci"]
    violations = [
        message
        for path in paths
        for message in check_plan(json.loads(Path(path).read_text()), ci=ci)
    ]
    for message in violations:
        print(f"POLICY VIOLATION {message}")
    if not violations:
        print("pay-per-use policy passed")
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
