"""Free books (Open Library) and articles (Wikipedia) for a topic (Slice 5f).

Both URLs are fixed here: the caller only supplies words to search for, never a URL or a host
(no SSRF). Requests are bounded in time and size and name the app, as Wikimedia asks.
"""

import json
import re
import urllib.request
from collections.abc import Callable
from html import unescape
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

OPEN_LIBRARY_SEARCH = "https://openlibrary.org/search.json"
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
ALLOWED_HOSTS = frozenset({"openlibrary.org", "en.wikipedia.org"})
USER_AGENT = "study-planner-tools/1.0 (personal learning project)"
TIMEOUT_SECONDS = 3
MAX_RESPONSE_BYTES = 1_000_000
MAX_RESULTS = 5
BOOK_CANDIDATES = 20  # Open Library returns books that are not free too; keep the free ones
DESCRIPTION_CHARACTERS = 200
FREE_ACCESS = {
    "public": "Free to read on Open Library",
    "borrowable": "Borrow free on Open Library",
}
_TAG = re.compile(r"<[^>]+>")


class ResourceUnavailableError(RuntimeError):
    """The source could not be read, or answered in an unexpected shape."""


def book_url(query: str) -> str:
    fields = "key,title,author_name,first_publish_year,ebook_access"
    params = {"q": query, "fields": fields, "limit": BOOK_CANDIDATES}
    return f"{OPEN_LIBRARY_SEARCH}?{urlencode(params)}"


def article_url(query: str) -> str:
    params = {
        "action": "query",
        "list": "search",
        "srsearch": query,
        "srlimit": MAX_RESULTS,
        "srprop": "snippet",
        "format": "json",
        "utf8": 1,
    }
    return f"{WIKIPEDIA_API}?{urlencode(params)}"


def http_get(url: str, open_url: Callable[..., Any] = urllib.request.urlopen) -> bytes:
    """Read one of the fixed hosts, bounded in time and size."""
    if urlsplit(url).hostname not in ALLOWED_HOSTS:
        raise ResourceUnavailableError("Not an allowed host")
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with open_url(request, timeout=TIMEOUT_SECONDS) as response:
            body: bytes = response.read(MAX_RESPONSE_BYTES + 1)
    except Exception as error:
        raise ResourceUnavailableError("The source is unavailable") from error
    if len(body) > MAX_RESPONSE_BYTES:
        raise ResourceUnavailableError("The answer is too large")
    return body


def _json(body: bytes) -> dict[str, Any]:
    try:
        data = json.loads(body)
    except ValueError as error:
        raise ResourceUnavailableError("The answer is not JSON") from error
    if not isinstance(data, dict):
        raise ResourceUnavailableError("Unexpected answer")
    return data


def _plain(text: str) -> str:
    return " ".join(unescape(_TAG.sub("", text)).split())[:DESCRIPTION_CHARACTERS]


def find_books(body: bytes) -> list[dict[str, str]]:
    """Free or borrowable books only, at most five."""
    docs = _json(body).get("docs")
    if not isinstance(docs, list):
        raise ResourceUnavailableError("Unexpected answer")
    books = []
    for doc in docs:
        access = doc.get("ebook_access")
        if access not in FREE_ACCESS or not doc.get("key") or not doc.get("title"):
            continue
        authors = doc.get("author_name") or []
        year = doc.get("first_publish_year")
        source = ", ".join(str(part) for part in (authors[:1] + [year]) if part) or "Open Library"
        books.append(
            {
                "id": str(doc["key"]),
                "title": str(doc["title"]),
                "source": source,
                "description": FREE_ACCESS[access],
            }
        )
    return books[:MAX_RESULTS]


def find_articles(body: bytes) -> list[dict[str, str]]:
    """Wikipedia articles, identified by page ID."""
    search = _json(body).get("query", {}).get("search")
    if not isinstance(search, list):
        raise ResourceUnavailableError("Unexpected answer")
    return [
        {
            "id": str(page["pageid"]),
            "title": str(page["title"]),
            "source": "Wikipedia",
            "description": _plain(str(page.get("snippet", ""))),
        }
        for page in search[:MAX_RESULTS]
    ]


def canned_get(url: str) -> bytes:
    """Offline answers for --fake and --local (D8), shaped like the real APIs."""
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    words = (query.get("q") or query.get("srsearch") or [""])[0]
    if parts.hostname == "openlibrary.org":
        docs = [
            {
                "key": "/works/OL1000001W",
                "title": f"An introduction to {words}",
                "author_name": ["Sample Author"],
                "first_publish_year": 2021,
                "ebook_access": "borrowable",
            },
            {
                "key": "/works/OL1000002W",
                "title": f"{words}: a field guide",
                "ebook_access": "public",
            },
        ]
        return json.dumps({"docs": docs}).encode()
    if parts.hostname == "en.wikipedia.org":
        pages = [
            {
                "pageid": 1000001,
                "title": words.title(),
                "snippet": f"Sample article about {words}.",
            },
            {"pageid": 1000002, "title": f"History of {words}", "snippet": ""},
        ]
        return json.dumps({"query": {"search": pages}}).encode()
    raise ResourceUnavailableError("Not an allowed host")
