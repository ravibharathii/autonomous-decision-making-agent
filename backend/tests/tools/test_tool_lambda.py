"""Slice 5a: the tool code behind the Gateway (the Lambda), with no network (AC-04, AC-05)."""

import json
import logging
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from study_planner_tools import handler
from study_planner_tools.course_search import search_knowledge_base
from study_planner_tools.whats_new import (
    FEED_URL,
    FeedUnavailableError,
    canned_feed,
    fetch_feed,
    find_updates,
)

NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


def rss(*items: str) -> bytes:
    return ("<rss><channel>" + "".join(items) + "</channel></rss>").encode()


def item(title: str, link: str, date: str, description: str = "") -> str:
    return (
        f"<item><title>{title}</title><link>{link}</link><pubDate>{date}</pubDate>"
        f"<description><![CDATA[{description}]]></description></item>"
    )


FEED = rss(
    item(
        "Amazon Bedrock AgentCore Memory adds metadata",
        "https://aws.amazon.com/a",
        "Fri, 20 Nov 2026 10:00:00 GMT",
        "<p>Long-term <b>memory</b> for agents.</p>",
    ),
    item("Strands Agents adds hooks", "https://aws.amazon.com/b", "Sat, 21 Nov 2026 10:00:00 GMT"),
    item("Amazon S3 lower prices", "https://aws.amazon.com/c", "Sat, 21 Nov 2026 11:00:00 GMT"),
    item("AgentCore Runtime old news", "https://aws.amazon.com/d", "Mon, 01 Jun 2026 10:00:00 GMT"),
    "<item><title>Broken item without a date</title><link>https://aws.amazon.com/e</link></item>",
    item("Agents in AgentCore Gateway", "https://aws.amazon.com/f", "not a date"),
)


def test_matches_the_query_newest_and_most_relevant_first() -> None:
    updates = find_updates(FEED, "AgentCore memory for agents", NOW)

    assert [u["title"] for u in updates] == [
        "Amazon Bedrock AgentCore Memory adds metadata",
        "Strands Agents adds hooks",
    ]
    first = updates[0]
    assert first["url"] == "https://aws.amazon.com/a"
    assert first["published"] == "2026-11-20"
    assert first["summary"] == "Long-term memory for agents."
    assert first["update_id"].startswith("upd-") and len(first["update_id"]) == 16
    assert (
        find_updates(FEED, "AgentCore memory for agents", NOW)[0]["update_id"] == first["update_id"]
    )


def test_old_items_short_words_and_malformed_items_are_skipped() -> None:
    assert find_updates(FEED, "runtime", NOW) == []
    assert find_updates(FEED, "a an to", NOW) == []
    assert find_updates(b"not xml", "agents", NOW) == []


def test_at_most_five_results() -> None:
    many = rss(
        *(
            item(f"Agents news {n}", f"https://aws.amazon.com/{n}", "Sat, 21 Nov 2026 10:00:00 GMT")
            for n in range(8)
        )
    )

    assert len(find_updates(many, "agents", NOW)) == 5


def test_the_feed_is_fetched_only_from_the_fixed_url_with_a_timeout() -> None:
    calls: list[tuple[str, float]] = []

    class Response:
        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self, limit: int) -> bytes:
            return b"<rss/>"

    def opener(request: Any, timeout: float) -> Response:
        calls.append((request.full_url, timeout))
        return Response()

    assert fetch_feed(opener) == b"<rss/>"
    assert calls == [(FEED_URL, 3)]
    assert FEED_URL == "https://aws.amazon.com/about-aws/whats-new/recent/feed/"


def test_a_feed_failure_is_reported() -> None:
    def opener(request: Any, timeout: float) -> Any:
        raise TimeoutError("slow")

    with pytest.raises(FeedUnavailableError):
        fetch_feed(opener)


def test_the_canned_feed_is_always_recent() -> None:
    updates = find_updates(canned_feed(NOW), "agent", NOW)

    assert 1 <= len(updates) <= 5
    assert all(u["url"].startswith("https://aws.amazon.com/") for u in updates)


def test_knowledge_base_search_filters_by_subject_and_maps_citation_fields() -> None:
    calls: list[dict[str, Any]] = []

    class Runtime:
        def retrieve(self, **arguments: Any) -> dict[str, Any]:
            calls.append(arguments)
            return {
                "retrievalResults": [
                    {
                        "content": {"text": "Runtime hosts agents."},
                        "score": 0.81234,
                        "location": {"s3Location": {"uri": "s3://b/runtime.md"}},
                        "metadata": {
                            "x-amz-bedrock-kb-chunk-id": "chunk-1",
                            "source_id": "src-1",
                            "title": "Runtime guide",
                            "official_url": "https://docs.aws.amazon.com/runtime",
                            "version": "2026-11",
                        },
                    },
                    {
                        "content": {"text": "No metadata."},
                        "score": 0.5,
                        "location": {"s3Location": {"uri": "s3://b/x.md"}},
                    },
                ]
            }

    results = search_knowledge_base(Runtime(), "KB123", "aws-bedrock-agentcore", "runtime", 5)

    assert calls == [
        {
            "knowledgeBaseId": "KB123",
            "retrievalQuery": {"text": "runtime"},
            "retrievalConfiguration": {
                "vectorSearchConfiguration": {
                    "numberOfResults": 5,
                    "filter": {"equals": {"key": "subject_id", "value": "aws-bedrock-agentcore"}},
                }
            },
        }
    ]
    assert results[0] == {
        "chunk_id": "chunk-1",
        "text": "Runtime hosts agents.",
        "score": 0.8123,
        "source_id": "src-1",
        "title": "Runtime guide",
        "official_url": "https://docs.aws.amazon.com/runtime",
        "version": "2026-11",
    }
    assert results[1]["title"] == "Untitled source"
    assert len(results[1]["chunk_id"]) == 16


def context(tool: str) -> SimpleNamespace:
    custom = {"bedrockAgentCoreToolName": f"study-planner-tools___{tool}"}
    return SimpleNamespace(client_context=SimpleNamespace(custom=custom))


@pytest.fixture
def tools(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any]]:
    seen: list[tuple[str, Any]] = []
    monkeypatch.setenv("KNOWLEDGE_BASE_ID", "KB123")
    monkeypatch.setenv("ALLOWED_SUBJECTS", "aws-bedrock-agentcore,azure-ai-foundry")
    monkeypatch.setattr(
        handler,
        "search_knowledge_base",
        lambda runtime, kb, subject, query, limit: (
            seen.append(("search", (kb, subject, query, limit))) or [{"chunk_id": "c1"}]
        ),
    )
    monkeypatch.setattr(handler, "_runtime", lambda: "runtime")
    monkeypatch.setattr(handler, "fetch_feed", lambda: FEED)
    monkeypatch.setattr(handler, "_now", lambda: NOW)
    return seen


def test_the_handler_dispatches_on_the_gateway_tool_name(
    tools: list[tuple[str, Any]], caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    found = handler.lambda_handler(
        {"subject_id": "aws-bedrock-agentcore", "query": "runtime", "limit": 9},
        context("search_course_material"),
    )

    assert found == {"results": [{"chunk_id": "c1"}]}
    assert tools == [("search", ("KB123", "aws-bedrock-agentcore", "runtime", 5))]
    news = handler.lambda_handler({"query": "AgentCore memory"}, context("aws_whats_new"))
    assert [u["url"] for u in news["results"]] == ["https://aws.amazon.com/a"]
    assert "tool=aws_whats_new results=1" in caplog.text
    assert "AgentCore memory" not in caplog.text
    assert "runtime" not in caplog.text


@pytest.mark.parametrize(
    ("tool", "event", "error"),
    [
        ("drop_tables", {}, "Unknown tool"),
        ("search_course_material", {"subject_id": "nope", "query": "x"}, "Unknown subject"),
        ("search_course_material", {"subject_id": "azure-ai-foundry", "query": " "}, "query"),
        ("search_course_material", {"subject_id": "azure-ai-foundry", "query": "x" * 501}, "query"),
        (
            "search_course_material",
            {"subject_id": "azure-ai-foundry", "query": "x", "limit": "5"},
            "limit",
        ),
        ("aws_whats_new", {"query": ""}, "query"),
        ("aws_whats_new", {"query": "x" * 101}, "query"),
        ("aws_whats_new", {"query": 7}, "query"),
    ],
)
def test_bad_calls_are_refused_and_nothing_is_called(
    tools: list[tuple[str, Any]], tool: str, event: dict[str, Any], error: str
) -> None:
    result = handler.lambda_handler(event, context(tool))

    assert error in result["error"]
    assert tools == []


def test_a_feed_failure_is_a_tool_error(
    tools: list[tuple[str, Any]], monkeypatch: pytest.MonkeyPatch
) -> None:
    def down() -> bytes:
        raise FeedUnavailableError("down")

    monkeypatch.setattr(handler, "fetch_feed", down)

    assert handler.lambda_handler({"query": "agents"}, context("aws_whats_new")) == {
        "error": "The AWS What's New feed is unavailable"
    }


def test_results_are_json_serializable(tools: list[tuple[str, Any]]) -> None:
    json.dumps(handler.lambda_handler({"query": "agents"}, context("aws_whats_new")))


def test_the_lambda_creates_its_runtime_client_once(monkeypatch: pytest.MonkeyPatch) -> None:
    created: list[str] = []
    monkeypatch.setattr(handler.boto3, "client", lambda name: created.append(name) or name)
    handler._runtime.cache_clear()

    assert handler._runtime() == handler._runtime() == "bedrock-agent-runtime"
    assert created == ["bedrock-agent-runtime"]
    assert handler._now().tzinfo is UTC
