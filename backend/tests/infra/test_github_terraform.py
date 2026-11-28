"""Slice 5b: the Identity API-key provider, the GitHub OpenAPI target and the gateway role
(AC-01, AC-02, AC-07)."""

import re
from pathlib import Path

from study_planner_api.tool_gateway import ALLOWED_TOOLS, APP_ONLY_TOOLS, GITHUB_TOOLS

BASELINE = Path(__file__).resolve().parents[3] / "infra" / "baseline"
GITHUB_TF = (BASELINE / "github.tf").read_text()
TOOLS_TF = (BASELINE / "tools.tf").read_text()
MAIN_TF = (BASELINE / "main.tf").read_text()
VARIABLES_TF = (BASELINE / "variables.tf").read_text()


def _block(text: str, start: str) -> str:
    begin = text.index(start)
    depth = 0
    for index in range(text.index("{", begin), len(text)):
        depth += {"{": 1, "}": -1}.get(text[index], 0)
        if depth == 0:
            return text[begin : index + 1]
    raise AssertionError(start)


def _statement(policy: str, sid: str) -> str:
    match = re.search(rf'Sid\s+= "{sid}"(.*?)\n      \}}', policy, re.S)
    assert match is not None, sid
    return match.group(1)


def test_the_token_is_only_ever_write_only_and_ephemeral() -> None:
    provider = _block(
        GITHUB_TF, 'resource "aws_bedrockagentcore_api_key_credential_provider" "github"'
    )
    assert re.search(r"api_key_wo\s+= coalesce\(var.github_token, local.key_not_sent\)\n", provider)
    assert re.search(r"api_key_wo_version\s+= var.github_token_version", provider)
    assert not re.search(r"\n\s*api_key\s*=", provider)
    variable = _block(VARIABLES_TF, 'variable "github_token"')
    assert "ephemeral   = true" in variable and "sensitive   = true" in variable


def test_the_target_reaches_only_the_sandbox_repository_issues() -> None:
    assert 'github_issues_path = "/repos/${var.github_owner}/${var.github_repo}/issues"' in (
        GITHUB_TF
    )
    assert re.findall(r'url = "(https://[^"]+)"', GITHUB_TF) == ["https://api.github.com"]
    assert re.findall(r"\(local\.(\w+)\) = \{", GITHUB_TF) == ["github_issues_path"]
    assert GITHUB_TF.count('enum = ["study-log"]') == 2


def test_the_openapi_operations_are_exactly_the_app_only_tools() -> None:
    operations = re.findall(r'operationId = "(\w+)"', GITHUB_TF)

    assert set(operations) == GITHUB_TOOLS
    assert GITHUB_TOOLS <= APP_ONLY_TOOLS <= set(ALLOWED_TOOLS)
    create_required = re.search(r'required = \["title", "body", "labels"\]', GITHUB_TF)
    assert create_required is not None
    assert ALLOWED_TOOLS["create_study_log_issue"][0] == {"title", "body", "labels"}
    assert ALLOWED_TOOLS["find_study_log_issues"][0] == frozenset()


def test_the_gateway_sends_the_token_as_a_bearer_header() -> None:
    target = _block(GITHUB_TF, 'resource "aws_bedrockagentcore_gateway_target" "github"')

    assert "gateway_identifier = aws_bedrockagentcore_gateway.tools.gateway_id" in target
    assert re.search(r'credential_location\s+= "HEADER"', target)
    assert re.search(r'credential_parameter_name\s+= "Authorization"', target)
    assert re.search(r'credential_prefix\s+= "Bearer"', target)


def test_the_gateway_role_reads_only_this_key_with_exact_resources() -> None:
    policy = _block(GITHUB_TF, 'resource "aws_iam_role_policy" "gateway_github"')

    assert set(re.findall(r'"((?:bedrock-agentcore|secretsmanager):\w+)"', policy)) == {
        "bedrock-agentcore:GetWorkloadAccessToken",
        "bedrock-agentcore:GetResourceApiKey",
        "secretsmanager:GetSecretValue",
    }
    assert "*" not in policy
    key = _statement(policy, "GitHubStudyLogKeyOnly")
    assert "aws_bedrockagentcore_api_key_credential_provider.github.credential_provider_arn" in key
    assert "token-vault/default" in key
    secret = _statement(policy, "GitHubStudyLogSecretOnly")
    assert "api_key_secret_arn[0].secret_arn" in secret


def test_the_gateway_passes_tool_error_details_to_its_only_caller() -> None:
    gateway = _block(TOOLS_TF, 'resource "aws_bedrockagentcore_gateway" "tools"')

    assert re.search(r'exception_level = "DEBUG"', gateway)
    assert re.search(r'authorizer_type\s+= "AWS_IAM"', gateway)


def test_the_app_role_cannot_read_the_token() -> None:
    app = MAIN_TF[
        MAIN_TF.index("app_policy_statements = [") : MAIN_TF.index(
            'resource "aws_iam_role_policy" "app"'
        )
    ]

    assert "GetResourceApiKey" not in app
    assert "GetWorkloadAccessToken" not in app
    assert "secretsmanager" not in app


def test_plan_and_apply_need_no_token_unless_it_is_rotated() -> None:
    """Slice 7b (D7): CI plans and applies without the token; null leaves the stored key as is."""
    variable = _block(VARIABLES_TF, 'variable "github_token"')
    assert re.search(r"\n\s*default\s+= null\n", variable)


def test_the_placeholder_is_never_a_key() -> None:
    """Slice 7b (D7): what CI passes instead of a key says so, and the CI plan check refuses any
    change to a credential provider, so the placeholder is never sent."""
    assert re.search(r'key_not_sent\s+= "not-sent: [^"]+"', MAIN_TF)
