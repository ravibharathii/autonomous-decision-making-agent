"""Slice 5b: the app-only GitHub tools on the tools port (AC-02, AC-07, AC-10)."""

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.fake_github import FakeGitHub
from study_planner_api.local_course_material import LocalRetriever
from study_planner_api.tool_gateway import (
    APP_ONLY_TOOLS,
    MODEL_TOOLS,
    LocalToolGateway,
    McpToolGateway,
    ToolNotOfferedError,
    ToolUnavailableError,
)

ISSUE = {"number": 7, "html_url": "https://github.com/o/r/issues/7", "title": "t", "body": "b"}


def server(*, github: bool = True, find_items: list[dict[str, Any]] | None = None) -> MCPServer:
    """Tools named the way AgentCore Gateway names a Lambda target's and an OpenAPI target's."""
    mcp = MCPServer("fake-gateway")

    @mcp.tool(name="study-planner-tools___search_course_material")
    def search(subject_id: str, query: str, limit: int = 5) -> dict[str, Any]:
        return {"results": []}

    @mcp.tool(name="study-planner-tools___aws_whats_new")
    def news(query: str) -> dict[str, Any]:
        return {"results": []}

    if github:

        @mcp.tool(name="github-study-log___create_study_log_issue")
        def create(title: str, body: str, labels: list[str]) -> str:
            if title == "denied":
                raise ToolError(
                    'Client error: API request failed with status: 401 - {"message": "Bad'
                    ' credentials"}'
                )
            return json.dumps(ISSUE | {"title": title, "body": body})

        @mcp.tool(name="github-study-log___find_study_log_issues")
        def find(labels: str = "", state: str = "", per_page: int = 30) -> str:
            return json.dumps(find_items if find_items is not None else [ISSUE])

    return mcp


def gateway(mcp: MCPServer) -> McpToolGateway:
    return McpToolGateway(lambda: Client(mcp))


def test_the_allow_list_has_two_classes_of_tool() -> None:
    assert MODEL_TOOLS == {"search_course_material", "aws_whats_new"}
    assert {"create_study_log_issue", "find_study_log_issues"} <= APP_ONLY_TOOLS


def test_app_only_tools_are_called_through_their_own_door(spans: InMemorySpanExporter) -> None:
    tools = gateway(server())

    created = tools.call_app_only(
        "create_study_log_issue", {"title": "t", "body": "b", "labels": ["study-log"]}
    )
    found = tools.call_app_only("find_study_log_issues", {"labels": "study-log"})

    assert created["number"] == 7 and created["html_url"].endswith("/issues/7")
    assert found == {"items": [ISSUE]}
    assert tools.offers("create_study_log_issue")
    calls = [s for s in spans.get_finished_spans() if s.name == "gateway.call"]
    assert [c.attributes["gateway.tool"] for c in calls if c.attributes] == [
        "create_study_log_issue",
        "find_study_log_issues",
    ]


def test_the_model_door_refuses_app_only_tools() -> None:
    tools = gateway(server())

    with pytest.raises(ToolUnavailableError, match="not allowed"):
        tools.call("create_study_log_issue", {"title": "t", "body": "b", "labels": []})
    with pytest.raises(ToolUnavailableError, match="not allowed"):
        tools.call_app_only("search_course_material", {"subject_id": "s", "query": "q"})


def test_missing_github_tools_fail_only_the_github_calls() -> None:
    tools = gateway(server(github=False))

    assert tools.call("aws_whats_new", {"query": "x"}) == {"results": []}
    assert not tools.offers("create_study_log_issue")
    with pytest.raises(ToolNotOfferedError):
        tools.call_app_only("create_study_log_issue", {"title": "t", "body": "b", "labels": []})


def test_a_github_error_keeps_its_status_but_never_its_text(spans: InMemorySpanExporter) -> None:
    result = gateway(server()).call_app_only(
        "create_study_log_issue", {"title": "denied", "body": "b", "labels": ["study-log"]}
    )

    assert result["status"] == 401
    assert "error" in result
    call = next(s for s in spans.get_finished_spans() if s.name == "gateway.call")
    assert call.attributes is not None
    assert call.attributes["gateway.status"] == "error"
    assert call.attributes["gateway.http_status"] == 401
    assert "Bad credentials" not in json.dumps(dict(call.attributes))


def test_an_empty_list_is_items_not_an_error() -> None:
    result = gateway(server(find_items=[])).call_app_only("find_study_log_issues", {})

    assert result == {"items": []}


def test_the_local_port_runs_github_in_process(tmp_path: Any) -> None:
    github = FakeGitHub("local/study-log-sandbox")
    tools = LocalToolGateway(
        ["s"], LocalRetriever(tmp_path), lambda: datetime(2026, 11, 22, tzinfo=UTC), github
    )

    created = tools.call_app_only(
        "create_study_log_issue", {"title": "t", "body": "b", "labels": ["study-log"]}
    )

    assert created["number"] == 1
    assert tools.call_app_only("find_study_log_issues", {})["items"][0]["number"] == 1
    assert tools.offers("find_study_log_issues")
    with pytest.raises(ToolUnavailableError, match="not allowed"):
        tools.call("create_study_log_issue", {})
    with pytest.raises(ToolUnavailableError, match="not allowed"):
        tools.call_app_only("aws_whats_new", {"query": "x"})


def test_a_local_timeout_is_unavailable(tmp_path: Any) -> None:
    github = FakeGitHub("local/r")
    github.fail = "timeout_after"
    tools = LocalToolGateway(["s"], LocalRetriever(tmp_path), github=github)

    with pytest.raises(ToolUnavailableError):
        tools.call_app_only(
            "create_study_log_issue", {"title": "t", "body": "b", "labels": ["study-log"]}
        )
    assert len(github.issues) == 1  # created, then the answer was lost
