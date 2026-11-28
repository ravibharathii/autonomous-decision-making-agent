"""Slice 5a: the real MCP streamable HTTP path with SigV4, against a local server (AC-02)."""

import socket
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
import uvicorn
from mcp.server.mcpserver import MCPServer

from study_planner_api.tool_gateway import McpToolGateway, ToolUnavailableError, signed_connector


class Credentials:
    access_key = "AKIDEXAMPLE"
    secret_key = "secret"
    token = "session-token"


def _server() -> MCPServer:
    server = MCPServer("local-gateway")

    @server.tool(name="study-planner-tools___search_course_material")
    def search(subject_id: str, query: str, limit: int = 5) -> dict[str, Any]:
        return {"results": []}

    @server.tool(name="study-planner-tools___aws_whats_new")
    def news(query: str) -> dict[str, Any]:
        return {"results": [{"update_id": "upd-1", "title": query}]}

    return server


@pytest.fixture(scope="module")
def gateway_url() -> Iterator[tuple[str, list[str]]]:
    """A local MCP server that, like an IAM-authorized Gateway, refuses unsigned requests."""
    seen: list[str] = []
    inner = _server().streamable_http_app()

    async def iam_guard(scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            authorization = headers.get(b"authorization", b"").decode()
            seen.append(authorization)
            if not authorization.startswith("AWS4-HMAC-SHA256") or b"x-amz-date" not in headers:
                await send({"type": "http.response.start", "status": 403, "headers": []})
                await send({"type": "http.response.body", "body": b"AccessDeniedException"})
                return
        await inner(scope, receive, send)

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(iam_guard, host="127.0.0.1", port=port, log_level="error")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    yield f"http://127.0.0.1:{port}/mcp", seen
    server.should_exit = True
    thread.join(5)


def test_signed_requests_discover_and_call_tools_over_http(
    gateway_url: tuple[str, list[str]],
) -> None:
    url, seen = gateway_url
    tools = McpToolGateway(signed_connector(url, "us-east-2", Credentials))

    assert tools.call("aws_whats_new", {"query": "AgentCore"}) == {
        "results": [{"update_id": "upd-1", "title": "AgentCore"}]
    }
    assert seen and all(value.startswith("AWS4-HMAC-SHA256") for value in seen)
    assert all("/bedrock-agentcore/aws4_request" in value for value in seen)


def test_an_unsigned_client_is_refused(gateway_url: tuple[str, list[str]]) -> None:
    from mcp import Client

    url, _ = gateway_url
    tools = McpToolGateway(lambda: Client(url))

    with pytest.raises(ToolUnavailableError):
        tools.call("aws_whats_new", {"query": "x"})
