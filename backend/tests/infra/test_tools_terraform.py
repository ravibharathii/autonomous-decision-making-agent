"""Slice 5a: the Gateway, its Lambda target and three roles in Terraform (AC-01, AC-06)."""

import re
from pathlib import Path

from study_planner_api.curricula import list_curricula
from study_planner_api.tool_gateway import ALLOWED_TOOLS, LAMBDA_RESOURCE_TOOLS, MODEL_TOOLS

BASELINE = Path(__file__).resolve().parents[3] / "infra" / "baseline"
TOOLS_TF = (BASELINE / "tools.tf").read_text()
MAIN_TF = (BASELINE / "main.tf").read_text()


def _block(text: str, start: str) -> str:
    begin = text.index(start)
    depth = 0
    for index in range(text.index("{", begin), len(text)):
        depth += {"{": 1, "}": -1}.get(text[index], 0)
        if depth == 0:
            return text[begin : index + 1]
    raise AssertionError(start)


def test_the_gateway_uses_iam_inbound_authorization_and_mcp() -> None:
    gateway = _block(TOOLS_TF, 'resource "aws_bedrockagentcore_gateway" "tools"')

    assert re.search(r'authorizer_type\s+= "AWS_IAM"', gateway)
    assert re.search(r'protocol_type\s+= "MCP"', gateway)


def test_the_target_declares_exactly_the_allow_listed_tools_and_inputs() -> None:
    target = _block(TOOLS_TF, 'resource "aws_bedrockagentcore_gateway_target" "tools"')
    payloads = [
        _block(target[match.start() :], "inline_payload {")
        for match in re.finditer(r"inline_payload \{", target)
    ]

    declared = {}
    for payload in payloads:
        name = re.search(r'name\s+= "(\w+)"\n\s+description', payload)
        assert name is not None
        properties = re.findall(r'property \{\s*name\s+= "(\w+)"(.*?)\n\s*\}', payload, re.S)
        declared[name.group(1)] = (
            frozenset(p for p, body in properties if re.search(r"required\s+= true", body)),
            frozenset(p for p, _ in properties),
        )
    # The Lambda target serves the model tools and (5f) the book and article searches; the
    # GitHub (5b) and YouTube (5f) targets serve the other app-only tools.
    assert declared == {name: ALLOWED_TOOLS[name] for name in MODEL_TOOLS | LAMBDA_RESOURCE_TOOLS}
    assert "gateway_iam_role {}" in target


def test_the_lambda_knows_every_configured_subject() -> None:
    subjects = re.search(r"subjects = \[(.*?)\]", TOOLS_TF, re.S)
    assert subjects is not None
    assert re.findall(r'"([\w-]+)"', subjects.group(1)) == [c.subject_id for c in list_curricula()]


def test_the_gateway_role_may_only_invoke_the_tool_lambda() -> None:
    policy = _block(TOOLS_TF, 'resource "aws_iam_role_policy" "gateway"')

    assert set(re.findall(r'"(lambda:\w+)"', policy)) == {"lambda:InvokeFunction"}
    assert "Resource = aws_lambda_function.tools.arn" in policy
    role = _block(TOOLS_TF, 'resource "aws_iam_role" "gateway"')
    assert "bedrock-agentcore.amazonaws.com" in role and "aws:SourceAccount" in role


def test_the_lambda_role_may_only_search_our_knowledge_base_and_log() -> None:
    policy = _block(TOOLS_TF, 'resource "aws_iam_role_policy" "tools"')

    assert set(re.findall(r'"((?:bedrock|logs|lambda|s3|dynamodb):\w+)"', policy)) == {
        "bedrock:Retrieve",
        "logs:CreateLogStream",
        "logs:PutLogEvents",
    }
    assert "aws_bedrockagent_knowledge_base.courses.arn" in policy
    assert "bedrock:InvokeModel" not in policy


def test_the_app_may_invoke_this_gateway_but_no_longer_retrieve() -> None:
    app = MAIN_TF[
        MAIN_TF.index("app_policy_statements = [") : MAIN_TF.index(
            'resource "aws_iam_role_policy" "app"'
        )
    ]

    assert "bedrock:Retrieve" not in app
    statement = re.search(r'Sid\s+= "InvokeToolGatewayOnly"(.*?)\}', app, re.S)
    assert statement is not None
    assert re.findall(r'"([\w-]+:\w+)"', statement.group(1)) == ["bedrock-agentcore:InvokeGateway"]
    assert "aws_bedrockagentcore_gateway.tools.gateway_arn" in statement.group(1)


def test_the_tool_logs_are_kept_seven_days() -> None:
    logs = _block(TOOLS_TF, 'resource "aws_cloudwatch_log_group" "tools"')

    assert re.search(r"retention_in_days = 7", logs)
