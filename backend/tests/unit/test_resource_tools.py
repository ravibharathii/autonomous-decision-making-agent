"""Slice 5f: the resource search tools are app-only, on the Gateway and offline (AC-02, AC-09)."""

import json
from typing import Any

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer

from study_planner_api.fake_youtube import FakeYouTube
from study_planner_api.local_course_material import LocalRetriever
from study_planner_api.tool_gateway import (
    APP_ONLY_TOOLS,
    GITHUB_TOOLS,
    MODEL_TOOLS,
    RESOURCE_TOOLS,
    YOUTUBE_SEARCH,
    LocalToolGateway,
    McpToolGateway,
    ToolUnavailableError,
    youtube_arguments,
)

VIDEO = {"id": {"videoId": "abcdefghijk"}, "snippet": {"title": "T", "channelTitle": "C"}}


def server() -> MCPServer:
    mcp = MCPServer("fake-gateway")

    @mcp.tool(name="study-planner-tools___search_course_material")
    def search(subject_id: str, query: str, limit: int = 5) -> dict[str, Any]:
        return {"results": []}

    @mcp.tool(name="study-planner-tools___aws_whats_new")
    def news(query: str) -> dict[str, Any]:
        return {"results": []}

    @mcp.tool(name="study-planner-tools___book_search")
    def books(query: str) -> dict[str, Any]:
        return {"results": [{"id": "/works/OL1W", "title": query}]}

    @mcp.tool(name="study-planner-tools___article_search")
    def articles(query: str) -> dict[str, Any]:
        return {"results": []}

    @mcp.tool(name="github-study-log___create_study_log_issue")
    def create(title: str, body: str, labels: list[str]) -> str:
        return "{}"

    @mcp.tool(name="github-study-log___find_study_log_issues")
    def find(labels: str = "", state: str = "", per_page: int = 30) -> str:
        return "[]"

    @mcp.tool(name="youtube-search___youtube_search")
    def youtube(
        part: str, q: str, type: str, safeSearch: str, maxResults: int, relevanceLanguage: str = ""
    ) -> str:
        return json.dumps({"items": [VIDEO]})

    return mcp


def test_the_resource_tools_are_app_only() -> None:
    assert RESOURCE_TOOLS == {"youtube_search", "book_search", "article_search"}
    assert APP_ONLY_TOOLS == GITHUB_TOOLS | RESOURCE_TOOLS
    assert not RESOURCE_TOOLS & MODEL_TOOLS


def test_the_youtube_arguments_are_fixed_except_the_words() -> None:
    assert youtube_arguments("Kubernetes operators") == {
        "part": "snippet",
        "type": "video",
        "safeSearch": "strict",
        "maxResults": 5,
        "relevanceLanguage": "en",
        "q": "Kubernetes operators",
    }


def test_the_gateway_offers_them_to_the_app_only() -> None:
    tools = McpToolGateway(lambda: Client(server()))

    assert tools.call_app_only(YOUTUBE_SEARCH, youtube_arguments("k8s"))["items"] == [VIDEO]
    assert tools.call_app_only("book_search", {"query": "k8s"})["results"][0]["title"] == "k8s"
    with pytest.raises(ToolUnavailableError):
        tools.call("book_search", {"query": "k8s"})


def test_offline_the_local_port_answers_every_resource_tool(tmp_path: Any) -> None:
    tools = LocalToolGateway([], LocalRetriever(tmp_path))

    videos = tools.call_app_only(YOUTUBE_SEARCH, youtube_arguments("Kubernetes operators"))
    books = tools.call_app_only("book_search", {"query": "Kubernetes operators"})
    articles = tools.call_app_only("article_search", {"query": "Kubernetes operators"})

    assert len(videos["items"]) == 3 and tools.youtube.searches == 1
    assert "Kubernetes operators" in videos["items"][0]["snippet"]["title"]
    assert books["results"] and articles["results"]
    assert tools.offers("youtube_search")


def test_the_fake_youtube_can_fail_once() -> None:
    youtube = FakeYouTube()
    youtube.fail = True

    assert youtube.run(youtube_arguments("x")) == {"error": "unavailable", "status": 500}
    assert "items" in youtube.run(youtube_arguments("x"))
