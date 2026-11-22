"""The read-only tools port (Slice 5a): AgentCore Gateway over MCP in the cloud, the same tool
code in-process locally.

The app never hands the model the Gateway's tool list. It discovers the tools once, checks the
allow-listed ones against their expected inputs (failing closed), and calls them by short name.

TOOLS_BACKEND=local (default): in-process, canned What's New feed, local course material, $0.
TOOLS_BACKEND=gateway: GATEWAY_URL (https, ends in /mcp) in GATEWAY_REGION (default us-east-2),
signed with SigV4 using the process's AWS credentials (the app role).
"""

import json
import logging
import threading
from collections.abc import Callable, Generator, Mapping, Sequence
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import anyio
import boto3
import httpx2
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from opentelemetry import trace

from study_planner_api.course_material import RetrievedChunk, Retriever
from study_planner_api.local_course_material import LocalRetriever
from study_planner_tools.handler import TARGET_SEPARATOR, run_tool
from study_planner_tools.whats_new import canned_feed

# Allow-list: tool -> (required inputs, all expected inputs). Must match infra/baseline/tools.tf.
ALLOWED_TOOLS: dict[str, tuple[frozenset[str], frozenset[str]]] = {
    "search_course_material": (
        frozenset({"subject_id", "query"}),
        frozenset({"subject_id", "query", "limit"}),
    ),
    "aws_whats_new": (frozenset({"query"}), frozenset({"query"})),
}
SIGNING_SERVICE = "bedrock-agentcore"
HTTP_TIMEOUT_SECONDS = 30

logger = logging.getLogger("study_planner_api")
tracer = trace.get_tracer("study_planner_api")


class ToolUnavailableError(RuntimeError):
    """The Gateway cannot be reached, or its tools do not match the allow-list."""


class ToolGatewayConfigurationError(ValueError):
    """Raised at startup when the tools settings are invalid."""


def _matches(tool: Any, name: str) -> bool:
    if not (tool.name == name or tool.name.endswith(TARGET_SEPARATOR + name)):
        return False
    schema = tool.input_schema or {}
    required_inputs, expected_inputs = ALLOWED_TOOLS[name]
    return required_inputs <= set(schema.get("required", [])) and expected_inputs <= set(
        schema.get("properties", {})
    )


def _parse(result: Any) -> dict[str, Any]:
    text = next((block.text for block in result.content if hasattr(block, "text")), "")
    if result.is_error:
        return {"error": text or "Tool error"}
    structured = result.structured_content
    if isinstance(structured, dict):
        inner = structured.get("result", structured)
        if isinstance(inner, dict):
            return inner
    data = json.loads(text)
    return data if isinstance(data, dict) else {"error": "Unexpected tool result"}


class McpToolGateway:
    """Allow-listed tools on an MCP server (AgentCore Gateway), discovered once."""

    def __init__(self, connect: Callable[[], Client]) -> None:
        self._connect = connect
        self._names: dict[str, str] | None = None
        # Strands runs a turn's tool calls concurrently: discover once, not once per call.
        self._discovery = threading.Lock()

    async def _list(self) -> list[Any]:
        async with self._connect() as client:
            return list((await client.list_tools()).tools)

    async def _call(self, name: str, arguments: dict[str, Any]) -> Any:
        async with self._connect() as client:
            return await client.call_tool(name, arguments)

    def _discover(self) -> dict[str, str]:
        with self._discovery:
            if self._names is None:
                self._names = self._list_and_check()
            return self._names

    def _list_and_check(self) -> dict[str, str]:
        with tracer.start_as_current_span("gateway.list_tools") as span:
            try:
                tools = anyio.run(self._list)
            except Exception as error:
                span.set_attribute("gateway.status", "unavailable")
                raise ToolUnavailableError("The tool gateway is unreachable") from error
            names = {
                name: next(tool.name for tool in tools if _matches(tool, name))
                for name in ALLOWED_TOOLS
                if any(_matches(tool, name) for tool in tools)
            }
            span.set_attribute("gateway.tools", sorted(tool.name for tool in tools))
            if set(names) != set(ALLOWED_TOOLS):
                span.set_attribute("gateway.status", "mismatch")
                raise ToolUnavailableError("Gateway tools do not match the allow-list")
            ignored = sorted(set(tool.name for tool in tools) - set(names.values()))
            if ignored:
                logger.info("gateway_tools_ignored names=%s", ",".join(ignored))
            span.set_attribute("gateway.status", "ok")
        return names

    def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if tool not in ALLOWED_TOOLS:
            raise ToolUnavailableError(f"Tool '{tool}' is not allowed")
        full_name = self._discover()[tool]
        with tracer.start_as_current_span("gateway.call") as span:
            span.set_attribute("gateway.tool", tool)
            try:
                result = _parse(anyio.run(self._call, full_name, arguments))
            except Exception as error:
                span.set_attribute("gateway.status", "unavailable")
                raise ToolUnavailableError(f"Tool '{tool}' could not be called") from error
            span.set_attribute("gateway.status", "error" if "error" in result else "ok")
            span.set_attribute("gateway.results", len(result.get("results", [])))
            return result


class LocalToolGateway:
    """The Lambda's tool code, run in-process with a canned feed (--fake and --local)."""

    def __init__(
        self,
        subjects: Sequence[str],
        retriever: Retriever,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._subjects = list(subjects)
        self._retriever = retriever
        self._now = now

    def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        now = self._now()
        return run_tool(
            tool,
            arguments,
            subjects=self._subjects,
            search=lambda subject, query, limit: [
                asdict(chunk) for chunk in self._retriever.search(query, subject, limit)
            ],
            read_feed=lambda: canned_feed(now),
            now=now,
        )


class GatewayRetriever:
    """Course search through the tools port: the app holds no Knowledge Base permission."""

    def __init__(self, tools: McpToolGateway) -> None:
        self._tools = tools

    def search(self, query: str, subject_id: str, limit: int) -> list[RetrievedChunk]:
        result = self._tools.call(
            "search_course_material", {"subject_id": subject_id, "query": query, "limit": limit}
        )
        if "error" in result:
            raise ToolUnavailableError("Course search failed")
        return [RetrievedChunk(**chunk) for chunk in result["results"]]


class SigV4HttpAuth(httpx2.Auth):
    """Sign each MCP request with SigV4 for AgentCore Gateway IAM inbound authorization."""

    requires_request_body = True

    def __init__(self, credentials: Any, region: str) -> None:
        self._credentials = credentials
        self._region = region

    def auth_flow(self, request: httpx2.Request) -> Generator[httpx2.Request, httpx2.Response]:
        signed = AWSRequest(
            method=request.method,
            url=str(request.url),
            data=request.content,
            headers={"Content-Type": request.headers.get("content-type", "")},
        )
        SigV4Auth(self._credentials, SIGNING_SERVICE, self._region).add_auth(signed)
        for header in ("Authorization", "X-Amz-Date", "X-Amz-Security-Token"):
            if header in signed.headers:
                request.headers[header] = signed.headers[header]
        yield request


def app_credentials() -> Any:
    """The process's AWS credentials (the assumed app role), frozen for signing."""
    credentials = boto3.Session().get_credentials()
    if credentials is None:
        raise ToolUnavailableError("No AWS credentials for the tool gateway")
    return credentials.get_frozen_credentials()


def signed_connector(url: str, region: str, credentials: Callable[[], Any]) -> Callable[[], Client]:
    """A new MCP client per call: streamable HTTP, every request signed with SigV4."""

    def connect() -> Client:
        http = httpx2.AsyncClient(
            auth=SigV4HttpAuth(credentials(), region), timeout=HTTP_TIMEOUT_SECONDS
        )
        return Client(streamable_http_client(url, http_client=http))

    return connect


def tool_gateway_factory(
    env: Mapping[str, str], subjects: Sequence[str]
) -> Callable[[], LocalToolGateway | McpToolGateway]:
    """Validate settings now; return a function that builds the tools port on first use."""
    backend = env.get("TOOLS_BACKEND", "local").strip()
    if backend == "local":
        root = Path(env.get("COURSE_MATERIAL_DIR", ".course-material"))
        return lambda: LocalToolGateway(subjects, LocalRetriever(root))
    if backend == "gateway":
        url = env.get("GATEWAY_URL", "").strip()
        if not url:
            raise ToolGatewayConfigurationError("TOOLS_BACKEND=gateway needs GATEWAY_URL")
        if not url.startswith("https://"):
            raise ToolGatewayConfigurationError("GATEWAY_URL must be an https URL")
        region = env.get("GATEWAY_REGION", "us-east-2")
        connect = signed_connector(url, region, app_credentials)
        return lambda: McpToolGateway(connect)
    raise ToolGatewayConfigurationError(f"TOOLS_BACKEND must be local or gateway; got '{backend}'")
