"""Tests for the pay-per-use allow-list policy over `terraform show -json` plans (ADR 0002)."""

import json
import runpy
import sys
from pathlib import Path

import pytest

from study_planner_infra.allowlist import check_plan, main


def change(
    resource_type: str,
    after: dict[str, object] | None = None,
    actions: list[str] | None = None,
    mode: str = "managed",
) -> dict[str, object]:
    return {
        "address": f"{resource_type}.this",
        "mode": mode,
        "type": resource_type,
        "change": {"actions": actions or ["create"], "after": after or {}},
    }


def plan(*changes: dict[str, object]) -> dict[str, object]:
    return {"resource_changes": list(changes)}


def test_approved_pay_per_use_resources_pass() -> None:
    assert (
        check_plan(
            plan(
                change("aws_s3_bucket"),
                change("aws_iam_role"),
                change("aws_dynamodb_table", {"billing_mode": "PAY_PER_REQUEST"}),
                change("aws_cloudwatch_log_group", {"retention_in_days": 7}),
                change("aws_xray_trace_segment_destination"),
                change("aws_caller_identity", mode="data"),
                change("aws_nat_gateway", actions=["delete"]),
                change("aws_nat_gateway", actions=["no-op"]),
            )
        )
        == []
    )


@pytest.mark.parametrize(
    ("resource_type", "reason"),
    [
        ("aws_nat_gateway", "hourly charge while idle"),
        ("aws_opensearchserverless_collection", "minimum capacity billed while idle"),
        ("aws_kms_key", "monthly charge per key"),
    ],
)
def test_banned_resources_fail_with_the_reason(resource_type: str, reason: str) -> None:
    violations = check_plan(plan(change(resource_type)))

    assert violations == [f"{resource_type}.this: {resource_type} is banned ({reason})"]


def test_unknown_resource_types_fail_closed() -> None:
    assert check_plan(plan(change("aws_sagemaker_endpoint"))) == [
        "aws_sagemaker_endpoint.this: aws_sagemaker_endpoint is not on the pay-per-use allow-list"
    ]


@pytest.mark.parametrize(
    ("resource_type", "after", "message"),
    [
        (
            "aws_dynamodb_table",
            {"billing_mode": "PROVISIONED"},
            "DynamoDB tables must use PAY_PER_REQUEST billing",
        ),
        (
            "aws_cloudwatch_log_group",
            {"retention_in_days": 30},
            "log groups must keep data for 1 to 7 days",
        ),
        (
            "aws_cloudwatch_log_group",
            {"retention_in_days": 0},
            "log groups must keep data for 1 to 7 days",
        ),
    ],
)
def test_approved_types_with_idle_cost_settings_fail(
    resource_type: str, after: dict[str, object], message: str
) -> None:
    assert check_plan(plan(change(resource_type, after, actions=["update"]))) == [
        f"{resource_type}.this: {message}"
    ]


def test_command_line_reports_violations_and_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    good = tmp_path / "good.json"
    good.write_text(json.dumps(plan(change("aws_iam_role"))))
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(plan(change("aws_nat_gateway"))))

    assert main([str(good)]) == 0
    assert "pay-per-use policy passed" in capsys.readouterr().out
    assert main([str(bad)]) == 1
    assert "aws_nat_gateway is banned" in capsys.readouterr().out


def test_module_entry_point_exits_with_the_policy_result(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(plan(change("aws_kms_key"))))
    monkeypatch.setattr("sys.argv", ["allowlist", str(bad)])
    monkeypatch.delitem(sys.modules, "study_planner_infra.allowlist", raising=False)

    with pytest.raises(SystemExit) as exited:
        runpy.run_module("study_planner_infra.allowlist", run_name="__main__")

    assert exited.value.code == 1


S3_VECTORS_KNOWLEDGE_BASE = {
    "knowledge_base_configuration": [{"type": "VECTOR"}],
    "storage_configuration": [{"type": "S3_VECTORS"}],
}


def test_retrieval_resources_on_s3_vectors_pass() -> None:
    assert (
        check_plan(
            plan(
                change("aws_s3vectors_vector_bucket"),
                change("aws_s3vectors_index"),
                change("aws_bedrockagent_knowledge_base", S3_VECTORS_KNOWLEDGE_BASE),
                change("aws_bedrockagent_data_source"),
            )
        )
        == []
    )


@pytest.mark.parametrize(
    "after",
    [
        {**S3_VECTORS_KNOWLEDGE_BASE, "storage_configuration": [{"type": "OPENSEARCH_SERVERLESS"}]},
        {**S3_VECTORS_KNOWLEDGE_BASE, "storage_configuration": []},
        {**S3_VECTORS_KNOWLEDGE_BASE, "knowledge_base_configuration": [{"type": "MANAGED"}]},
        {},
    ],
)
def test_knowledge_bases_must_be_vector_type_on_s3_vectors(after: dict[str, object]) -> None:
    assert check_plan(plan(change("aws_bedrockagent_knowledge_base", after))) == [
        "aws_bedrockagent_knowledge_base.this: knowledge bases must be VECTOR type stored in "
        "S3_VECTORS (ADR 0002)"
    ]


def test_agentcore_memory_with_short_expiry_and_a_built_in_strategy_passes() -> None:
    assert (
        check_plan(
            plan(
                change("aws_bedrockagentcore_memory", {"event_expiry_duration": 30}),
                change("aws_bedrockagentcore_memory_strategy", {"type": "USER_PREFERENCE"}),
            )
        )
        == []
    )


@pytest.mark.parametrize(
    ("resource_type", "after", "message"),
    [
        (
            "aws_bedrockagentcore_memory",
            {"event_expiry_duration": 90},
            "memory events must expire within 30 days",
        ),
        (
            "aws_bedrockagentcore_memory",
            {"event_expiry_duration": 30, "memory_execution_role_arn": "arn:aws:iam::1:role/x"},
            "memory must not run models in our account (no execution role)",
        ),
        (
            "aws_bedrockagentcore_memory_strategy",
            {"type": "CUSTOM"},
            "memory strategies must be built in (custom ones bill model use)",
        ),
    ],
)
def test_agentcore_memory_settings_are_checked(
    resource_type: str, after: dict[str, object], message: str
) -> None:
    assert check_plan(plan(change(resource_type, after))) == [f"{resource_type}.this: {message}"]


def test_gateway_and_lambda_tools_pass_with_iam_authorization() -> None:
    assert (
        check_plan(
            plan(
                change("aws_bedrockagentcore_gateway", {"authorizer_type": "AWS_IAM"}),
                change("aws_bedrockagentcore_gateway_target"),
                change("aws_lambda_function"),
            )
        )
        == []
    )


def test_a_gateway_without_inbound_authorization_fails() -> None:
    assert check_plan(
        plan(change("aws_bedrockagentcore_gateway", {"authorizer_type": "NONE"}))
    ) == [
        "aws_bedrockagentcore_gateway.this: gateways must authorize callers (AWS_IAM or CUSTOM_JWT)"
    ]


def test_provisioned_lambda_concurrency_is_banned() -> None:
    assert check_plan(plan(change("aws_lambda_provisioned_concurrency_config"))) == [
        "aws_lambda_provisioned_concurrency_config.this: aws_lambda_provisioned_concurrency_config"
        " is banned (hourly charge while idle)"
    ]


def test_an_api_key_provider_with_a_write_only_key_passes() -> None:
    assert (
        check_plan(
            plan(
                change(
                    "aws_bedrockagentcore_api_key_credential_provider",
                    {"name": "github-study-log", "api_key": None, "api_key_wo_version": 1},
                )
            )
        )
        == []
    )


def test_an_api_key_provider_whose_key_would_be_stored_in_state_fails() -> None:
    stored = change("aws_bedrockagentcore_api_key_credential_provider", {"api_key": "secret"})
    assert check_plan(plan(stored)) == [
        "aws_bedrockagentcore_api_key_credential_provider.this: API keys must be set with the"
        " write-only api_key_wo, never api_key (it is kept in state)"
    ]


def test_a_guardrail_and_its_version_pass_they_bill_only_per_check() -> None:
    # Slice 6b: Bedrock Guardrails cost nothing idle; ApplyGuardrail is billed per 1,000
    # characters checked.
    assert (
        check_plan(plan(change("aws_bedrock_guardrail"), change("aws_bedrock_guardrail_version")))
        == []
    )


KEY_PROVIDER = "aws_bedrockagentcore_api_key_credential_provider"


@pytest.mark.parametrize("actions", [["create"], ["update"], ["delete", "create"], ["delete"]])
def test_ci_never_creates_or_changes_a_key_provider(actions: list[str]) -> None:
    """Slice 7b (D7): CI holds no third-party key, only a placeholder that is never sent unless
    the provider changes. So in CI any change to a provider is refused; rotation stays local."""
    violations = check_plan(plan(change(KEY_PROVIDER, actions=actions)), ci=True)
    assert violations == [
        f"{KEY_PROVIDER}.this: credential providers change only from the owner's machine"
        " (make cloud-apply with the .env files), never in CI"
    ]


def test_ci_allows_an_unchanged_key_provider_and_local_runs_allow_changes() -> None:
    unchanged = plan(change(KEY_PROVIDER, actions=["no-op"]))
    assert check_plan(unchanged, ci=True) == []
    assert check_plan(plan(change(KEY_PROVIDER, actions=["update"]))) == []


def test_the_command_takes_a_ci_flag(tmp_path: Path) -> None:
    rotated = tmp_path / "rotated.json"
    rotated.write_text(json.dumps(plan(change(KEY_PROVIDER, actions=["update"]))))
    assert main([str(rotated)]) == 0
    assert main(["--ci", str(rotated)]) == 1


PROTECTED = [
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
]


@pytest.mark.parametrize("resource_type", PROTECTED)
@pytest.mark.parametrize("actions", [["delete"], ["delete", "create"], ["create", "delete"]])
def test_ci_never_deletes_or_replaces_data_or_its_protection(
    resource_type: str, actions: list[str]
) -> None:
    """Slice 7b: the first CI plan read a 403 as a missing bucket and planned to delete and
    re-create its public access block and policy. In CI, deleting or replacing what holds data
    or protects it fails the plan; that stays a reviewed run from the owner's machine."""
    after = {"billing_mode": "PAY_PER_REQUEST"} if resource_type == "aws_dynamodb_table" else {}
    violations = check_plan(plan(change(resource_type, after, actions=actions)), ci=True)
    assert violations == [
        f"{resource_type}.this: CI never deletes or replaces data or its protection"
        f" ({' then '.join(actions)}); run it from the owner's machine after review"
    ]


def test_ci_still_creates_and_updates_protected_resources_and_local_runs_may_delete() -> None:
    created = plan(change("aws_s3_bucket"), change("aws_s3_bucket_policy", actions=["update"]))
    assert check_plan(created, ci=True) == []
    assert check_plan(plan(change("aws_s3_bucket", actions=["delete", "create"]))) == []


def test_ci_may_delete_what_holds_no_data() -> None:
    assert check_plan(plan(change("aws_lambda_function", actions=["delete"])), ci=True) == []
