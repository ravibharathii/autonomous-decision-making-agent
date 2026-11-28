"""Slice 7: the API on Lambda behind an IAM-protected function URL, the agents on AgentCore
Runtime, one artifact, two least-privilege roles (AC-02, AC-04, AC-06)."""

import re
from pathlib import Path

from study_planner_infra.allowlist import check_plan

BASELINE = Path(__file__).resolve().parents[3] / "infra" / "baseline"
HOSTING_TF = (BASELINE / "hosting.tf").read_text()
MAIN_TF = (BASELINE / "main.tf").read_text()
OUTPUTS_TF = (BASELINE / "outputs.tf").read_text()
ROOT = BASELINE.parents[1]


def _has(text: str, key: str, value: str) -> bool:
    """key = value, whatever alignment terraform fmt chose."""
    return re.search(rf"\b{re.escape(key)}\s+=\s+{re.escape(value)}", text) is not None


def _block(text: str, start: str) -> str:
    begin = text.index(start)
    depth = 0
    for index in range(text.index("{", begin), len(text)):
        depth += {"{": 1, "}": -1}.get(text[index], 0)
        if depth == 0:
            return text[begin : index + 1]
    raise AssertionError(start)


def test_the_api_runs_on_lambda_arm64_with_the_web_adapter() -> None:
    api = _block(HOSTING_TF, 'resource "aws_lambda_function" "api"')
    assert _has(api, "runtime", '"python3.13"') and '["arm64"]' in api
    assert _has(api, "handler", '"run.sh"') and _has(api, "timeout", "120")
    assert "layer:LambdaAdapterLayerArm64:30" in HOSTING_TF
    assert _has(api, "AWS_LAMBDA_EXEC_WRAPPER", '"/opt/bootstrap"')
    assert _has(api, "s3_object_version", "aws_s3_object.bundle.version_id")
    for key, value in (
        ("AGENTS_BACKEND", '"runtime"'),
        ("GUARDRAIL_MODE", '"enforce"'),
        ("COURSE_MATERIAL_BACKEND", '"gateway"'),
        ("OTEL_EXPORTER_SIGV4_SERVICE", '"xray"'),
    ):
        assert _has(api, key, value), key
    assert "ADMIN_TOKEN" not in api  # the admin app stays local


def test_the_function_url_needs_a_signed_request() -> None:
    url = _block(HOSTING_TF, 'resource "aws_lambda_function_url" "api"')
    assert _has(url, "authorization_type", '"AWS_IAM"')
    assert 'output "api_url"' in OUTPUTS_TF


def test_the_agents_run_on_agentcore_runtime_from_the_same_artifact() -> None:
    runtime = _block(HOSTING_TF, 'resource "aws_bedrockagentcore_agent_runtime" "agents"')
    assert _has(runtime, "entry_point", '["runtime_main.py"]')
    assert _has(runtime, "runtime", '"PYTHON_3_13"')
    assert _has(runtime, "version_id", "aws_s3_object.bundle.version_id")
    assert _has(runtime, "network_mode", '"PUBLIC"')
    assert _has(runtime, "COURSE_MATERIAL_BACKEND", '"gateway"')
    assert "DYNAMODB" not in runtime and "AGENTS_BACKEND" not in runtime
    assert 'output "agent_runtime_arn"' in OUTPUTS_TF


def test_the_api_role_may_invoke_only_this_runtime() -> None:
    policy = _block(HOSTING_TF, 'resource "aws_iam_role_policy" "api"')
    assert "local.app_policy_statements" in policy  # the same rights as the local app role
    assert "local.invoke_agent_runtime_statement" in policy
    statement = HOSTING_TF[HOSTING_TF.index("invoke_agent_runtime_statement = {") :]
    statement = statement[: statement.index("\n  }")]
    assert '["bedrock-agentcore:InvokeAgentRuntime"]' in statement
    assert "aws_bedrockagentcore_agent_runtime.agents.agent_runtime_arn" in statement
    assert "*" not in statement.replace("runtime-endpoint/*", "")
    assert "local.app_policy_statements" in _block(MAIN_TF, 'resource "aws_iam_role_policy" "app"')


def test_the_agents_role_has_models_and_the_gateway_but_no_data() -> None:
    policy = _block(HOSTING_TF, 'resource "aws_iam_role_policy" "agents"')
    assert "local.catalog_model_arns" in policy
    assert "aws_bedrockagentcore_gateway.tools.gateway_arn" in policy
    assert "dynamodb" not in policy and "Memory" not in policy and "ApplyGuardrail" not in policy
    trust = _block(HOSTING_TF, 'resource "aws_iam_role" "agents"')
    assert "bedrock-agentcore.amazonaws.com" in trust and "aws:SourceAccount" in trust


def test_artifacts_have_their_own_private_versioned_bucket_and_logs_keep_7_days() -> None:
    assert 'resource "aws_s3_bucket_versioning" "artifacts"' in HOSTING_TF
    assert 'resource "aws_s3_bucket_public_access_block" "artifacts"' in HOSTING_TF
    assert '"aws:SecureTransport" = "false"' in HOSTING_TF
    assert re.findall(r"retention_in_days\s+=\s+(\d+)", HOSTING_TF) == ["7"]  # the API's
    wait = (ROOT / "scripts" / "wait-for-runtime.sh").read_text()
    assert "put-retention-policy" in wait and "--retention-in-days 7" in wait  # the runtime's


def test_every_new_resource_is_pay_per_use() -> None:
    types = set(re.findall(r'resource "(\w+)"', HOSTING_TF))
    plan = {
        "resource_changes": [
            {
                "address": f"{t}.x",
                "mode": "managed",
                "type": t,
                "change": {"actions": ["create"], "after": {"retention_in_days": 7}},
            }
            for t in types
        ]
    }
    assert check_plan(plan) == []


def test_deploy_and_the_proxy_are_one_command_each() -> None:
    makefile = (ROOT / "Makefile").read_text()
    assert "deploy:" in makefile and "deploy-check:" in makefile
    assert "./scripts/package.sh" in makefile
    proxy = (ROOT / "scripts" / "cloud-proxy.sh").read_text()
    assert "study_planner_infra.signing_proxy" in proxy and "tf_output api_url" in proxy
    package = (ROOT / "scripts" / "package.sh").read_text()
    for flag in (
        "--no-dev",
        "--frozen",
        "aarch64-manylinux2014",
        "--python-version 3.13",
        "--only-binary=:all:",
    ):
        assert flag in package, flag


def test_the_bundle_has_every_package_the_api_imports() -> None:
    # The first deploy failed: the API imports study_planner_tools, which was not packaged.
    sources = ROOT / "backend" / "src"
    imported = {"study_planner_api"}
    for package in ("study_planner_api", "study_planner_tools"):
        for path in (sources / package).glob("*.py"):
            imported |= set(
                re.findall(r"^\s*(?:from|import) (study_planner_\w+)", path.read_text(), re.M)
            )
    copied = re.search(
        r"^cp -R (.*) \"\$bundle/\"$", (ROOT / "scripts" / "package.sh").read_text(), re.M
    )
    assert copied is not None
    assert {p.removeprefix("src/") for p in copied.group(1).split()} == imported


def test_an_unchanged_bundle_plans_no_change() -> None:
    """Slice 7b: S3 gives a multipart upload an ETag that is not the file's MD5, so `etag` would
    differ on every plan and redeploy the API and the runtime. `source_hash` is kept in state."""
    bundle = _block(HOSTING_TF, 'resource "aws_s3_object" "bundle"')
    assert re.search(r"source_hash\s+= filemd5\(local.bundle_zip\)", bundle)
    assert not re.search(r"^\s*etag\s*=", bundle, re.M)
