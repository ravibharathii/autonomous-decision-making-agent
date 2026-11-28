"""Slice 5f: the YouTube key in AgentCore Identity, the fixed search target and the gateway role
(AC-09)."""

import json
import re
from pathlib import Path

from study_planner_api.tool_gateway import ALLOWED_TOOLS, youtube_arguments

BASELINE = Path(__file__).resolve().parents[3] / "infra" / "baseline"
YOUTUBE_TF = (BASELINE / "youtube.tf").read_text()
VARIABLES_TF = (BASELINE / "variables.tf").read_text()
MAIN_TF = (BASELINE / "main.tf").read_text()
MAKEFILE = (BASELINE.parents[1] / "Makefile").read_text()


def _block(text: str, start: str) -> str:
    begin = text.index(start)
    depth = 0
    for index in range(text.index("{", begin), len(text)):
        depth += {"{": 1, "}": -1}.get(text[index], 0)
        if depth == 0:
            return text[begin : index + 1]
    raise AssertionError(start)


def test_the_key_is_only_ever_write_only_and_ephemeral() -> None:
    provider = _block(
        YOUTUBE_TF, 'resource "aws_bedrockagentcore_api_key_credential_provider" "youtube"'
    )
    assert re.search(
        r"api_key_wo\s+= coalesce\(var.youtube_api_key, local.key_not_sent\)\n", provider
    )
    assert re.search(r"api_key_wo_version\s+= var.youtube_api_key_version", provider)
    assert not re.search(r"\n\s*api_key\s*=", provider)
    variable = _block(VARIABLES_TF, 'variable "youtube_api_key"')
    assert "ephemeral   = true" in variable and "sensitive   = true" in variable
    assert "YOUTUBE_API_KEY" in MAKEFILE and "TF_VAR_youtube_api_key" in MAKEFILE


def test_the_target_reaches_only_the_search_endpoint_with_fixed_parameters() -> None:
    assert re.findall(r'url = "(https://[^"]+)"', YOUTUBE_TF) == ["https://www.googleapis.com"]
    assert re.findall(r'"(/youtube/v3/[\w/]+)" = \{', YOUTUBE_TF) == ["/youtube/v3/search"]
    assert re.findall(r'operationId = "(\w+)"', YOUTUBE_TF) == ["youtube_search"]
    fixed = youtube_arguments("x")
    for name in ("part", "type", "safeSearch", "relevanceLanguage"):
        assert re.search(rf'name\s+= "{name}"(.|\n)*?enum = \["{fixed[name]}"\]', YOUTUBE_TF), name
    assert re.search(r"maximum = 5", YOUTUBE_TF)
    assert re.search(r'name\s+= "q"(.|\n)*?maxLength = 100', YOUTUBE_TF)
    required = set(json.loads(re.search(r"youtube_required = (\[.*?\])", YOUTUBE_TF).group(1)))  # type: ignore[union-attr]
    assert required == ALLOWED_TOOLS["youtube_search"][0]


def test_the_gateway_sends_the_key_as_the_key_query_parameter() -> None:
    target = _block(YOUTUBE_TF, 'resource "aws_bedrockagentcore_gateway_target" "youtube"')

    assert re.search(r'credential_location\s+= "QUERY_PARAMETER"', target)
    assert re.search(r'credential_parameter_name\s+= "key"', target)
    assert "credential_prefix" not in target


def test_the_gateway_role_reads_only_this_key() -> None:
    policy = _block(YOUTUBE_TF, 'resource "aws_iam_role_policy" "gateway_youtube"')

    assert set(re.findall(r'"((?:bedrock-agentcore|secretsmanager):\w+)"', policy)) == {
        "bedrock-agentcore:GetResourceApiKey",
        "secretsmanager:GetSecretValue",
    }
    assert "*" not in policy
    assert "aws_bedrockagentcore_api_key_credential_provider.youtube.credential_provider_arn" in (
        policy
    )
    assert "youtube.api_key_secret_arn[0].secret_arn" in policy


def test_the_app_role_cannot_read_the_key() -> None:
    app = MAIN_TF[
        MAIN_TF.index("app_policy_statements = [") : MAIN_TF.index(
            'resource "aws_iam_role_policy" "app"'
        )
    ]

    assert "GetResourceApiKey" not in app and "secretsmanager" not in app


def test_plan_and_apply_need_no_key_unless_it_is_rotated() -> None:
    """Slice 7b (D7): CI plans and applies without the key; null leaves the stored key as is."""
    variable = _block(VARIABLES_TF, 'variable "youtube_api_key"')
    assert re.search(r"\n\s*default\s+= null\n", variable)
