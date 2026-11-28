"""Recent AWS announcements from the public What's New RSS feed.

The URL is a constant: the model only ever supplies words to match, never a URL (no SSRF).
"""

import hashlib
import re
import urllib.request
from collections.abc import Callable
from datetime import datetime, timedelta
from email.utils import format_datetime, parsedate_to_datetime
from html import unescape
from typing import Any
from xml.etree import ElementTree

FEED_URL = "https://aws.amazon.com/about-aws/whats-new/recent/feed/"
WINDOW_DAYS = 90
MAX_RESULTS = 5
TIMEOUT_SECONDS = 3
MAX_QUERY_CHARACTERS = 100
MAX_FEED_BYTES = 5_000_000
SUMMARY_CHARACTERS = 300
_STOPWORDS = {"and", "for", "the", "with", "how", "what", "new", "aws", "amazon"}


class FeedUnavailableError(RuntimeError):
    """The feed could not be read in time."""


def fetch_feed(open_url: Callable[..., Any] = urllib.request.urlopen) -> bytes:
    """Read the fixed feed URL, bounded in time and size."""
    request = urllib.request.Request(FEED_URL, headers={"User-Agent": "study-planner-tools"})
    try:
        with open_url(request, timeout=TIMEOUT_SECONDS) as response:
            content: bytes = response.read(MAX_FEED_BYTES)
            return content
    except Exception as error:
        raise FeedUnavailableError("The AWS What's New feed is unavailable") from error


def _terms(query: str) -> set[str]:
    return {
        word
        for word in re.findall(r"[a-z0-9]+", query.lower())
        if len(word) >= 3 and word not in _STOPWORDS
    }


def _plain(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def find_updates(feed: bytes, query: str, now: datetime) -> list[dict[str, Any]]:
    """Items from the last WINDOW_DAYS that share words with the query: best match, then newest."""
    terms = _terms(query)
    try:
        items = ElementTree.fromstring(feed).iter("item")
    except ElementTree.ParseError:
        return []
    scored = []
    for element in items:
        title = (element.findtext("title") or "").strip()
        link = (element.findtext("link") or "").strip()
        try:
            published = parsedate_to_datetime(element.findtext("pubDate") or "")
        except (TypeError, ValueError):
            continue
        if not title or not link or now - published > timedelta(days=WINDOW_DAYS):
            continue
        summary = _plain(element.findtext("description") or "")
        score = len(terms & _terms(f"{title} {summary}"))
        if score:
            scored.append((score, published, title, link, summary))
    scored.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
    return [
        {
            "update_id": "upd-" + hashlib.sha256(link.encode()).hexdigest()[:12],
            "title": title,
            "url": link,
            "published": published.date().isoformat(),
            "summary": summary[:SUMMARY_CHARACTERS],
        }
        for _, published, title, link, summary in scored[:MAX_RESULTS]
    ]


_CANNED = (
    ("Amazon Bedrock AgentCore Memory adds long-term memory metadata", "agentcore-memory", 2),
    ("Strands Agents adds new hooks for agent loops", "strands-hooks", 5),
    ("AgentCore Gateway supports more MCP tool targets for agents", "gateway-targets", 9),
    ("Amazon Bedrock adds a new Claude model for agents", "bedrock-claude", 14),
)


def canned_feed(now: datetime) -> bytes:
    """A small offline feed for --fake and --local, always within the window."""
    items = "".join(
        f"<item><title>{title}</title>"
        f"<link>https://aws.amazon.com/about-aws/whats-new/sample/{slug}/</link>"
        f"<pubDate>{format_datetime(now - timedelta(days=age))}</pubDate>"
        f"<description>Sample announcement for offline runs: {title}.</description></item>"
        for title, slug, age in _CANNED
    )
    return f"<rss><channel>{items}</channel></rss>".encode()
