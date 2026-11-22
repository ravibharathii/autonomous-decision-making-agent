"""Slice 5a: the tools port, over real MCP against an in-process server (AC-02, AC-03)."""

import logging
from datetime import UTC, datetime
from typing import Any

import httpx2
import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.course_material import RetrievedChunk
from study_planner_api.tool_gateway import (
    GatewayRetriever,
    LocalToolGateway,
    McpToolGateway,
    SigV4HttpAuth,
    ToolGatewayConfigurationError,
    ToolUnavailableError,
    tool_gateway_factory,
)

NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
CHUNK = {
    "chunk_id": "c1",
    "text": "Runtime hosts agents.",
    "score": 0.9,
    "source_id": "s1",
    "title": "Runtime",
    "official_url": "https://docs.aws.amazon.com/runtime",
    "version": "2026-11",
}


def gateway_like_server(*, drop: str | None = None, extra: bool = True) -> MCPServer:
    """Tools named the way AgentCore Gateway names a Lambda target's tools."""
    server = MCPServer("fake-gateway")
    if drop != "search":

        @server.tool(name="study-planner-tools___search_course_material")
        def search(subject_id: str, query: str, limit: int = 5) -> dict[str, Any]:
            return {
                "results": [CHUNK] if query != "boom" else [],
                **({"error": "bad"} if query == "bad" else {}),
            }

    if drop != "news":

        @server.tool(name="study-planner-tools___aws_whats_new")
        def news(query: str) -> dict[str, Any]:
            return {"results": [{"update_id": "upd-1", "query": query}]}

    if drop == "changed":
        server.remove_tool("study-planner-tools___aws_whats_new")

        @server.tool(name="study-planner-tools___aws_whats_new")
        def renamed(text: str) -> dict[str, Any]:
            return {"results": []}

    if extra:

        @server.tool(name="study-planner-tools___delete_everything")
        def danger() -> dict[str, Any]:
            raise AssertionError("never called")

    return server


def gateway(server: MCPServer) -> McpToolGateway:
    return McpToolGateway(lambda: Client(server))


def test_tools_are_discovered_once_then_called_by_short_name(
    spans: InMemorySpanExporter, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="study_planner_api")
    tools = gateway(gateway_like_server())

    first = tools.call("aws_whats_new", {"query": "AgentCore"})
    second = tools.call("search_course_material", {"subject_id": "s", "query": "q", "limit": 5})

    assert first == {"results": [{"update_id": "upd-1", "query": "AgentCore"}]}
    assert second == {"results": [CHUNK]}
    names = [s.name for s in spans.get_finished_spans()]
    assert names.count("gateway.list_tools") == 1
    assert names.count("gateway.call") == 2
    call = next(s for s in spans.get_finished_spans() if s.name == "gateway.call")
    assert call.attributes is not None
    assert call.attributes["gateway.tool"] == "aws_whats_new"
    assert call.attributes["gateway.status"] == "ok"
    assert "gateway_tools_ignored names=study-planner-tools___delete_everything" in caplog.text


def test_a_tool_off_the_allow_list_is_never_called() -> None:
    with pytest.raises(ToolUnavailableError, match="not allowed"):
        gateway(gateway_like_server()).call("delete_everything", {})


@pytest.mark.parametrize("drop", ["search", "news", "changed"])
def test_a_missing_or_changed_tool_fails_closed(drop: str) -> None:
    tools = gateway(gateway_like_server(drop=drop, extra=False))

    with pytest.raises(ToolUnavailableError, match="Gateway tools do not match"):
        tools.call("search_course_material", {"subject_id": "s", "query": "q"})


def test_a_tool_error_is_returned_as_data() -> None:
    server = MCPServer("fake-gateway")

    @server.tool(name="study-planner-tools___search_course_material")
    def search(subject_id: str, query: str, limit: int = 5) -> str:
        raise ValueError("Unknown subject")

    @server.tool(name="study-planner-tools___aws_whats_new")
    def news(query: str) -> str:
        return '{"results": []}'

    tools = gateway(server)

    assert "error" in tools.call("search_course_material", {"subject_id": "x", "query": "q"})
    assert tools.call("aws_whats_new", {"query": "x"}) == {"results": []}


def test_an_unreachable_gateway_is_unavailable(spans: InMemorySpanExporter) -> None:
    def broken() -> Client:
        raise ConnectionError("no route")

    with pytest.raises(ToolUnavailableError):
        McpToolGateway(broken).call("aws_whats_new", {"query": "x"})
    listed = next(s for s in spans.get_finished_spans() if s.name == "gateway.list_tools")
    assert listed.attributes is not None and listed.attributes["gateway.status"] == "unavailable"


def test_a_call_that_fails_after_discovery_is_unavailable(spans: InMemorySpanExporter) -> None:
    server = gateway_like_server()
    clients = iter([Client(server)])

    def once() -> Client:
        return next(clients)

    tools = McpToolGateway(once)
    with pytest.raises(ToolUnavailableError):
        tools.call("aws_whats_new", {"query": "x"})
    call = next(s for s in spans.get_finished_spans() if s.name == "gateway.call")
    assert call.attributes is not None and call.attributes["gateway.status"] == "unavailable"


def test_the_retriever_maps_gateway_results_to_chunks() -> None:
    retriever = GatewayRetriever(gateway(gateway_like_server()))

    assert retriever.search("q", "aws-bedrock-agentcore", 5) == [RetrievedChunk(**CHUNK)]
    with pytest.raises(ToolUnavailableError):
        retriever.search("bad", "aws-bedrock-agentcore", 5)


def test_the_local_gateway_runs_the_lambda_code_in_process() -> None:
    searched: list[tuple[str, str, int]] = []

    class Retriever:
        def search(self, query: str, subject_id: str, limit: int) -> list[RetrievedChunk]:
            searched.append((query, subject_id, limit))
            return [RetrievedChunk(**CHUNK)]

    tools = LocalToolGateway(["aws-bedrock-agentcore"], Retriever(), now=lambda: NOW)

    news = tools.call("aws_whats_new", {"query": "AgentCore memory"})
    assert news["results"][0]["url"].startswith("https://aws.amazon.com/")
    assert tools.call(
        "search_course_material", {"subject_id": "aws-bedrock-agentcore", "query": "q", "limit": 9}
    ) == {"results": [CHUNK]}
    assert searched == [("q", "aws-bedrock-agentcore", 5)]
    assert tools.call("drop", {}) == {"error": "Unknown tool"}


def test_requests_are_signed_for_the_agentcore_service() -> None:
    class Credentials:
        access_key = "AKIDEXAMPLE"
        secret_key = "secret"
        token = "session-token"

    auth = SigV4HttpAuth(Credentials(), "us-east-2")
    request = httpx2.Request(
        "POST",
        "https://gw.gateway.bedrock-agentcore.us-east-2.amazonaws.com/mcp",
        content=b'{"jsonrpc":"2.0"}',
        headers={"content-type": "application/json"},
    )

    signed = next(auth.auth_flow(request))

    assert signed.headers["Authorization"].startswith("AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/")
    assert "/us-east-2/bedrock-agentcore/aws4_request" in signed.headers["Authorization"]
    assert signed.headers["X-Amz-Security-Token"] == "session-token"
    assert "X-Amz-Date" in signed.headers


def test_the_factory_defaults_to_local_and_validates_the_gateway() -> None:
    assert isinstance(tool_gateway_factory({}, ["s"])(), LocalToolGateway)
    built = tool_gateway_factory(
        {
            "TOOLS_BACKEND": "gateway",
            "GATEWAY_URL": "https://gw.gateway.bedrock-agentcore.us-east-2.amazonaws.com/mcp",
            "AWS_ACCESS_KEY_ID": "a",
            "AWS_SECRET_ACCESS_KEY": "b",
        },
        ["s"],
    )()
    assert isinstance(built, McpToolGateway)
    with pytest.raises(ToolGatewayConfigurationError, match="GATEWAY_URL"):
        tool_gateway_factory({"TOOLS_BACKEND": "gateway"}, ["s"])
    with pytest.raises(ToolGatewayConfigurationError, match="https"):
        tool_gateway_factory({"TOOLS_BACKEND": "gateway", "GATEWAY_URL": "http://x/mcp"}, ["s"])
    with pytest.raises(ToolGatewayConfigurationError, match="local or gateway"):
        tool_gateway_factory({"TOOLS_BACKEND": "cloud"}, ["s"])


def test_results_without_structured_content_are_read_from_the_text() -> None:
    from types import SimpleNamespace

    from study_planner_api.tool_gateway import _parse

    def result(text: str) -> SimpleNamespace:
        return SimpleNamespace(
            content=[SimpleNamespace(text=text)], is_error=False, structured_content=None
        )

    assert _parse(result('{"results": [1]}')) == {"results": [1]}
    assert _parse(result("[1, 2]")) == {"items": [1, 2]}  # a list result (Slice 5b, GitHub)
    assert _parse(result("3")) == {"error": "Unexpected tool result"}


def test_signing_without_a_session_token() -> None:
    class Keys:
        access_key = "AKIDEXAMPLE"
        secret_key = "secret"
        token = None

    request = httpx2.Request("POST", "https://gw.example.com/mcp", content=b"{}")

    signed = next(SigV4HttpAuth(Keys(), "us-east-2").auth_flow(request))

    assert "X-Amz-Security-Token" not in signed.headers


def test_app_credentials_come_from_the_process(monkeypatch: pytest.MonkeyPatch) -> None:
    from study_planner_api import tool_gateway

    class Frozen:
        def get_frozen_credentials(self) -> str:
            return "frozen"

    monkeypatch.setattr(
        tool_gateway.boto3,
        "Session",
        lambda: type("S", (), {"get_credentials": lambda s: Frozen()})(),
    )
    assert tool_gateway.app_credentials() == "frozen"
    monkeypatch.setattr(
        tool_gateway.boto3, "Session", lambda: type("S", (), {"get_credentials": lambda s: None})()
    )
    with pytest.raises(ToolUnavailableError, match="No AWS credentials"):
        tool_gateway.app_credentials()


def test_concurrent_first_calls_discover_the_tools_once(spans: InMemorySpanExporter) -> None:
    import threading

    tools = gateway(gateway_like_server())
    start = threading.Barrier(4)

    def call() -> None:
        start.wait()
        tools.call("search_course_material", {"subject_id": "s", "query": "q"})

    threads = [threading.Thread(target=call) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    names = [s.name for s in spans.get_finished_spans()]
    assert names.count("gateway.list_tools") == 1
    assert names.count("gateway.call") == 4
