"""The Gateway's Lambda target: one function, four read-only tools (course search and What's
New for agents; Slice 5f: free books and articles, for the app's resource finder only).

The Gateway passes the tool's arguments as the event and its name, prefixed by the target name,
in context.client_context.custom["bedrockAgentCoreToolName"]. Logs carry no queries or results.
"""

import logging
import os
import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from functools import cache
from typing import Any

import boto3

from study_planner_tools.course_search import MAX_RESULTS, search_knowledge_base
from study_planner_tools.free_resources import (
    ResourceUnavailableError,
    article_url,
    book_url,
    find_articles,
    find_books,
    http_get,
)
from study_planner_tools.whats_new import (
    MAX_QUERY_CHARACTERS,
    FeedUnavailableError,
    fetch_feed,
    find_updates,
)

TARGET_SEPARATOR = "___"
MAX_SEARCH_QUERY = 500
MAX_RESOURCE_QUERY = 100
RESOURCE_ERROR = "The resource search is unavailable"

logger = logging.getLogger()
logger.setLevel(logging.INFO)


class ToolInputError(ValueError):
    """The call is refused before anything is called."""


@cache
def _runtime() -> Any:
    return boto3.client("bedrock-agent-runtime")


def _now() -> datetime:
    return datetime.now(UTC)


def _query(event: dict[str, Any], longest: int) -> str:
    query = event.get("query")
    if not isinstance(query, str) or not query.strip() or len(query) > longest:
        raise ToolInputError(f"query must be 1 to {longest} characters")
    return query.strip()


SearchFunction = Callable[[str, str, int], list[dict[str, Any]]]
FEED_ERROR = "The AWS What's New feed is unavailable"


def _search(
    event: dict[str, Any], subjects: Sequence[str], search: SearchFunction
) -> list[dict[str, Any]]:
    if event.get("subject_id") not in subjects:
        raise ToolInputError("Unknown subject")
    query = _query(event, MAX_SEARCH_QUERY)
    limit = event.get("limit", MAX_RESULTS)
    if not isinstance(limit, int) or limit < 1:
        raise ToolInputError("limit must be a positive whole number")
    return search(str(event["subject_id"]), query, min(limit, MAX_RESULTS))


def run_tool(
    tool: str,
    event: dict[str, Any],
    *,
    subjects: Sequence[str],
    search: SearchFunction,
    read_feed: Callable[[], bytes],
    now: datetime,
    read_url: Callable[[str], bytes] = http_get,
) -> dict[str, Any]:
    """Validate and run one tool. Shared by the Lambda and the app's in-process tools."""
    try:
        if tool == "search_course_material":
            results: list[Any] = _search(event, subjects, search)
        elif tool == "aws_whats_new":
            results = find_updates(read_feed(), _query(event, MAX_QUERY_CHARACTERS), now)
        elif tool == "book_search":
            results = find_books(read_url(book_url(_query(event, MAX_RESOURCE_QUERY))))
        elif tool == "article_search":
            results = find_articles(read_url(article_url(_query(event, MAX_RESOURCE_QUERY))))
        else:
            raise ToolInputError("Unknown tool")
    except ToolInputError as error:
        return {"error": str(error)}
    except FeedUnavailableError:
        return {"error": FEED_ERROR}
    except ResourceUnavailableError:
        return {"error": RESOURCE_ERROR}
    return {"results": results}


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Run one tool for the Gateway; never log queries or results."""
    started = time.perf_counter()
    full_name = str(context.client_context.custom.get("bedrockAgentCoreToolName", ""))
    tool = full_name.split(TARGET_SEPARATOR, 1)[-1]
    knowledge_base_id = os.environ["KNOWLEDGE_BASE_ID"]
    result = run_tool(
        tool,
        event,
        subjects=os.environ["ALLOWED_SUBJECTS"].split(","),
        search=lambda subject, query, limit: search_knowledge_base(
            _runtime(), knowledge_base_id, subject, query, limit
        ),
        read_feed=fetch_feed,
        now=_now(),
    )
    if "error" in result:
        logger.warning("tool=%s refused_or_failed", tool)
    else:
        logger.info(
            "tool=%s results=%d duration_ms=%d",
            tool,
            len(result["results"]),
            round((time.perf_counter() - started) * 1000),
        )
    return result
