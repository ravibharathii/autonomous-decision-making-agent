"""Slice 5f: free books and articles from fixed public APIs, with no network (AC-02)."""

import json
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from study_planner_tools import handler
from study_planner_tools.free_resources import (
    MAX_RESPONSE_BYTES,
    TIMEOUT_SECONDS,
    USER_AGENT,
    ResourceUnavailableError,
    article_url,
    book_url,
    canned_get,
    find_articles,
    find_books,
    http_get,
)

BOOKS = {
    "docs": [
        {
            "key": "/works/OL1W",
            "title": "Kubernetes Operators",
            "author_name": ["Jason Dobies", "Joshua Wood"],
            "first_publish_year": 2020,
            "ebook_access": "borrowable",
        },
        {"key": "/works/OL2W", "title": "Paid only", "ebook_access": "no_ebook"},
        {"key": "/works/OL3W", "title": "Public domain", "ebook_access": "public"},
        {"key": "/works/OL4W", "title": "Print disabled", "ebook_access": "printdisabled"},
        {"title": "No key", "ebook_access": "public"},
    ]
    + [
        {"key": f"/works/OL{n}W", "title": f"Book {n}", "ebook_access": "public"}
        for n in range(5, 12)
    ]
}
ARTICLES = {
    "query": {
        "search": [
            {
                "pageid": 501,
                "title": "Kubernetes",
                "snippet": 'An <span class="x">open</span> system &amp; more',
            },
            {"pageid": 502, "title": "Operator pattern", "snippet": ""},
        ]
    }
}


def query_of(url: str) -> dict[str, list[str]]:
    return parse_qs(urlsplit(url).query)


def test_book_search_uses_the_fixed_open_library_url() -> None:
    url = book_url("Kubernetes operators")

    assert url.startswith("https://openlibrary.org/search.json?")
    params = query_of(url)
    assert params["q"] == ["Kubernetes operators"]
    assert "ebook_access" in params["fields"][0]


def test_only_free_or_borrowable_books_are_kept_at_most_five() -> None:
    books = find_books(json.dumps(BOOKS).encode())

    assert len(books) == 5
    assert books[0] == {
        "id": "/works/OL1W",
        "title": "Kubernetes Operators",
        "source": "Jason Dobies, 2020",
        "description": "Borrow free on Open Library",
    }
    assert books[1]["id"] == "/works/OL3W"
    assert books[1]["source"] == "Open Library"
    assert books[1]["description"] == "Free to read on Open Library"
    assert all(b["id"] not in {"/works/OL2W", "/works/OL4W"} for b in books)


def test_article_search_uses_the_fixed_wikipedia_url() -> None:
    url = article_url("Operator pattern")

    assert url.startswith("https://en.wikipedia.org/w/api.php?")
    params = query_of(url)
    assert params["srsearch"] == ["Operator pattern"]
    assert params["srlimit"] == ["5"] and params["list"] == ["search"]


def test_articles_carry_page_ids_and_plain_snippets() -> None:
    articles = find_articles(json.dumps(ARTICLES).encode())

    assert articles == [
        {
            "id": "501",
            "title": "Kubernetes",
            "source": "Wikipedia",
            "description": "An open system & more",
        },
        {"id": "502", "title": "Operator pattern", "source": "Wikipedia", "description": ""},
    ]


@pytest.mark.parametrize("parse", [find_books, find_articles])
def test_an_unexpected_answer_is_unavailable(parse: Any) -> None:
    with pytest.raises(ResourceUnavailableError):
        parse(b"not json")
    with pytest.raises(ResourceUnavailableError):
        parse(b'{"unexpected": true}')
    with pytest.raises(ResourceUnavailableError):
        parse(b"[1, 2]")


class Response:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def __enter__(self) -> "Response":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self, limit: int) -> bytes:
        return self.body[:limit]


def test_requests_name_the_app_and_are_bounded() -> None:
    seen: dict[str, Any] = {}

    def opener(request: Any, timeout: float) -> Response:
        seen.update(url=request.full_url, agent=request.get_header("User-agent"), timeout=timeout)
        return Response(b"{}")

    assert http_get(book_url("x"), opener) == b"{}"
    assert seen["agent"] == USER_AGENT and seen["timeout"] == TIMEOUT_SECONDS


def test_an_oversized_or_failing_response_is_unavailable() -> None:
    with pytest.raises(ResourceUnavailableError):
        http_get(book_url("x"), lambda request, timeout: Response(b"x" * (MAX_RESPONSE_BYTES + 1)))

    def broken(request: Any, timeout: float) -> Response:
        raise OSError("down")

    with pytest.raises(ResourceUnavailableError):
        http_get(book_url("x"), broken)


def test_only_the_two_fixed_hosts_can_be_fetched() -> None:
    with pytest.raises(ResourceUnavailableError):
        http_get("https://example.com/", lambda request, timeout: Response(b"{}"))


def test_the_canned_answers_work_offline() -> None:
    books = find_books(canned_get(book_url("Kubernetes operators")))
    articles = find_articles(canned_get(article_url("Kubernetes operators")))

    assert books and "Kubernetes operators" in books[0]["title"]
    assert articles and articles[0]["id"].isdigit()
    with pytest.raises(ResourceUnavailableError):
        canned_get("https://example.com/")


def run(tool: str, event: dict[str, Any], read_url: Any = canned_get) -> dict[str, Any]:
    from datetime import UTC, datetime

    return handler.run_tool(
        tool,
        event,
        subjects=[],
        search=lambda *a: [],
        read_feed=lambda: b"",
        now=datetime.now(UTC),
        read_url=read_url,
    )


def test_the_handler_runs_both_tools_and_checks_the_query() -> None:
    assert run("book_search", {"query": "Kubernetes operators"})["results"]
    assert run("article_search", {"query": "Kubernetes operators"})["results"]
    assert run("book_search", {"query": "x" * 101}) == {
        "error": "query must be 1 to 100 characters"
    }


def test_an_unavailable_source_is_an_error_result() -> None:
    def down(url: str) -> bytes:
        raise ResourceUnavailableError("down")

    assert run("article_search", {"query": "x"}, down) == {
        "error": "The resource search is unavailable"
    }
