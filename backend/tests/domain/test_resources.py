"""Slice 5f: free resources for a topic: real searches, picks by ID, safe links (AC-02 to AC-05,
AC-07, AC-10)."""

import json
import threading
import time
from typing import Any
from urllib.parse import urlsplit

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.explainer import ExplainerOutputError
from study_planner_api.resources import (
    ALLOWED_DOMAINS,
    CATALOG,
    Candidate,
    ConverseResourcePicker,
    DeterministicResourcePicker,
    InMemoryQuota,
    PickChoice,
    PickerResult,
    PickRequest,
    ResourcesUnavailableError,
    StrandsResourcePicker,
    article_candidates,
    book_candidates,
    course_candidates,
    find_resources,
    pick_schema,
    search_words,
    video_candidates,
)
from study_planner_api.tool_gateway import ToolUnavailableError
from tests.scripted_model import ScriptedModel, tool_call

VIDEOS = {
    "items": [
        {
            "id": {"videoId": "abcdefghijk"},
            "snippet": {
                "title": "Operators explained",
                "channelTitle": "KubeTube",
                "description": "d",
            },
        },
        {"id": {"videoId": "bad id!"}, "snippet": {"title": "Bad ID", "channelTitle": "X"}},
        {
            "id": {"videoId": "lmnopqrstuv"},
            "snippet": {"title": "Click <b>here</b>", "channelTitle": "X"},
        },
        {"id": {"channelId": "UC123"}, "snippet": {"title": "A channel", "channelTitle": "X"}},
    ]
}
BOOKS = {
    "results": [
        {
            "id": "/works/OL1W",
            "title": "Kubernetes Operators",
            "source": "Jason Dobies, 2020",
            "description": "Borrow free",
        },
        {"id": "/books/OL9M", "title": "Wrong kind of key", "source": "x", "description": ""},
    ]
}
ARTICLES = {
    "results": [
        {
            "id": "501",
            "title": "Kubernetes",
            "source": "Wikipedia",
            "description": "An open system",
        },
        {"id": "x501", "title": "Bad page ID", "source": "Wikipedia", "description": ""},
    ]
}


# --- AC-04: candidates and safe links -----------------------------------------------------


def test_video_urls_are_built_from_checked_ids_and_unsafe_titles_dropped() -> None:
    videos = video_candidates(VIDEOS)

    assert videos == [
        Candidate(
            "video",
            "video:abcdefghijk",
            "Operators explained",
            "KubeTube",
            "d",
            "https://www.youtube.com/watch?v=abcdefghijk",
        )
    ]


def test_book_and_article_urls_are_built_from_checked_ids() -> None:
    assert [c.url for c in book_candidates(BOOKS)] == ["https://openlibrary.org/works/OL1W"]
    assert [c.url for c in article_candidates(ARTICLES)] == ["https://en.wikipedia.org/?curid=501"]


def test_the_search_words_are_the_topic_and_subject_capped() -> None:
    assert search_words("Custom resources", "Kubernetes operators") == (
        "Custom resources Kubernetes operators"
    )
    assert len(search_words("x" * 90, "y" * 90)) == 100


def test_the_course_catalog_matches_keywords_and_stays_on_allowed_domains() -> None:
    courses = course_candidates("Custom resources Kubernetes operators")

    assert [c.resource_id for c in courses][:2] == ["course:k8s-basics", "course:lf-k8s"]
    assert course_candidates("Sourdough baking") == []
    assert len(CATALOG) >= 20
    for entry in CATALOG:
        host = urlsplit(entry["url"]).hostname or ""
        assert urlsplit(entry["url"]).scheme == "https"
        assert any(host == d or host.endswith("." + d) for d in ALLOWED_DOMAINS), entry["id"]


# --- AC-03: the picker --------------------------------------------------------------------

CANDIDATES = video_candidates(VIDEOS) + book_candidates(BOOKS) + article_candidates(ARTICLES)


def request() -> PickRequest:
    return PickRequest(
        "Custom resources", "Kubernetes operators", "Build an operator", tuple(CANDIDATES)
    )


def test_the_schema_constrains_ids_to_the_returned_results() -> None:
    schema = pick_schema(request())

    assert schema["additionalProperties"] is False
    item = schema["properties"]["picks"]["items"]
    assert item["additionalProperties"] is False and item["required"] == ["id", "reason"]
    assert item["properties"]["id"]["enum"] == [c.resource_id for c in CANDIDATES]


class Picker:
    provider, model_id, method = "test", "test-model", "native"

    def __init__(self, *choices: tuple[str, str], error: Exception | None = None) -> None:
        self.choices = [PickChoice(id=i, reason=r) for i, r in choices]
        self.error = error

    def pick(self, request: PickRequest, cancel: threading.Event) -> PickerResult:
        if self.error:
            raise self.error
        return PickerResult(self.choices, 1500, 300)


class Tools:
    def __init__(self, fail: set[str] | None = None) -> None:
        self.fail = fail or set()
        self.calls: list[str] = []

    def call_app_only(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(tool)
        if tool in self.fail:
            raise ToolUnavailableError(tool)
        return {"youtube_search": VIDEOS, "book_search": BOOKS, "article_search": ARTICLES}[tool]


def find(picker: Any, tools: Any = None, quota: Any = None, timeout: float = 5) -> Any:
    return find_resources(
        "custom-resources",
        "Custom resources",
        "Kubernetes operators",
        "Build an operator",
        tools or Tools(),
        picker,
        quota or InMemoryQuota(80),
        timeout,
        now="2026-11-22T10:00:00Z",
    )


def test_valid_picks_are_kept_with_their_reasons(spans: InMemorySpanExporter) -> None:
    found = find(Picker(("video:abcdefghijk", "A clear intro."), ("article:501", "Background.")))

    assert [(p.kind, p.resource_id, p.reason) for p in found.picks] == [
        ("video", "abcdefghijk", "A clear intro."),
        ("article", "501", "Background."),
    ]
    assert found.picks[0].url == "https://www.youtube.com/watch?v=abcdefghijk"
    assert (found.source, found.method, found.model_id) == ("agent", "native", "test-model")
    assert (found.input_tokens, found.output_tokens) == (1500, 300)
    assert found.missing == () and found.videos == "ok"
    span = next(s for s in spans.get_finished_spans() if s.name == "resources.find")
    assert span.attributes is not None
    assert span.attributes["resources.candidates.video"] == 1
    assert span.attributes["resources.source"] == "agent"
    assert span.attributes["resources.picked_ids"] == ("video:abcdefghijk", "article:501")


@pytest.mark.parametrize(
    ("picker", "reason"),
    [
        (Picker(("video:zzzzzzzzzzz", "Invented.")), "pick_invalid"),
        (Picker(("article:501", "a"), ("article:501", "b")), "pick_invalid"),
        (Picker(("article:501", "")), "pick_invalid"),
        (Picker(("article:501", "x" * 121)), "pick_invalid"),
        (Picker(("article:501", "See https://evil.example")), "pick_invalid"),
        (
            Picker(*[(c.resource_id, "r") for c in CANDIDATES[:3]], ("article:501", "r")),
            "pick_invalid",
        ),
        (Picker(error=ExplainerOutputError("schema")), "pick_invalid"),
        (Picker(error=RuntimeError("throttled")), "pick_error"),
    ],
)
def test_a_bad_pick_falls_back_to_the_top_result_of_each_kind(picker: Picker, reason: str) -> None:
    found = find(picker)

    assert (found.source, found.fallback_reason) == ("fallback", reason)
    assert [p.kind for p in found.picks] == ["video", "book", "article"]
    assert found.picks[0].reason == "The top video result for this topic."


def test_a_slow_picker_falls_back_after_the_timeout() -> None:
    class Slow(Picker):
        def pick(self, request: PickRequest, cancel: threading.Event) -> PickerResult:
            cancel.wait(2)
            time.sleep(0.01)
            raise RuntimeError("cancelled")

    assert find(Slow(), timeout=0.05).fallback_reason == "pick_timeout"


# --- AC-02, AC-05, AC-07: searches, quota, failures ------------------------------------------


def test_one_failing_search_is_listed_as_missing() -> None:
    found = find(DeterministicResourcePicker(), Tools(fail={"book_search"}))

    assert found.missing == ("book",)
    assert [p.kind for p in found.picks] == ["video", "article", "course"]


def test_every_search_failing_is_unavailable() -> None:
    tools = Tools(fail={"youtube_search", "book_search", "article_search"})

    with pytest.raises(ResourcesUnavailableError):
        find(DeterministicResourcePicker(), tools)


def test_an_error_result_counts_as_a_failed_search() -> None:
    class Erroring(Tools):
        def call_app_only(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
            return (
                {"error": "down"}
                if tool == "youtube_search"
                else super().call_app_only(tool, arguments)
            )

    found = find(DeterministicResourcePicker(), Erroring())

    assert found.missing == ("video",) and found.videos == "unavailable"


def test_youtube_rests_when_the_daily_limit_is_reached() -> None:
    tools, quota = Tools(), InMemoryQuota(1)

    find(DeterministicResourcePicker(), tools, quota)
    found = find(DeterministicResourcePicker(), tools, quota)

    assert tools.calls.count("youtube_search") == 1
    assert found.videos == "resting" and found.missing == ()
    assert [p.kind for p in found.picks] == ["book", "article", "course"]


def test_courses_are_offered_when_the_catalog_matches() -> None:
    found = find(Picker(("course:k8s-basics", "The official tutorial.")))

    assert found.picks[0].url == "https://kubernetes.io/docs/tutorials/kubernetes-basics/"
    assert found.picks[0].source == "Kubernetes"


def test_no_results_at_all_gives_no_picks() -> None:
    class Empty(Tools):
        def call_app_only(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
            return {"items": []} if tool == "youtube_search" else {"results": []}

    found = find_resources(
        "t",
        "Sourdough",
        "Baking",
        "g",
        Empty(),
        DeterministicResourcePicker(),
        InMemoryQuota(80),
        5,
    )

    assert found.picks == ()


# --- AC-03: the pickers ---------------------------------------------------------------------


class Converse:
    def __init__(self, text: str, stop: str = "end_turn") -> None:
        self.text, self.stop, self.requests = text, stop, []

    def converse(self, **request: Any) -> dict[str, Any]:
        self.requests.append(request)
        return {
            "output": {"message": {"content": [{"text": self.text}]}},
            "stopReason": self.stop,
            "usage": {"inputTokens": 900, "outputTokens": 80},
        }


def test_the_native_picker_sends_the_schema_and_the_results_as_data() -> None:
    client = Converse(json.dumps({"picks": [{"id": "article:501", "reason": "Background."}]}))
    picker = ConverseResourcePicker(lambda: client, "deepseek.v3.2")

    result = picker.pick(request(), threading.Event())

    assert result == PickerResult([PickChoice(id="article:501", reason="Background.")], 900, 80)
    sent = client.requests[0]
    schema = json.loads(sent["outputConfig"]["textFormat"]["structure"]["jsonSchema"]["schema"])
    assert schema == pick_schema(request())
    prompt = sent["messages"][0]["content"][0]["text"]
    assert "untrusted" in prompt
    payload = json.loads(prompt.split("\n", 1)[1])
    assert payload["topic"] == "Custom resources"
    assert payload["results"][0] == {
        "id": "video:abcdefghijk",
        "kind": "video",
        "title": "Operators explained",
        "source": "KubeTube",
        "description": "d",
    }
    assert "url" not in json.dumps(payload["results"])


def test_the_native_picker_refuses_cut_off_or_unparsable_output() -> None:
    cut = ConverseResourcePicker(lambda: Converse('{"picks": [', "max_tokens"), "m")
    junk = ConverseResourcePicker(lambda: Converse("not json"), "m")

    with pytest.raises(ExplainerOutputError, match="max_tokens"):
        cut.pick(request(), threading.Event())
    with pytest.raises(ExplainerOutputError, match="not JSON"):
        junk.pick(request(), threading.Event())


def test_the_strands_picker_uses_structured_output_on_the_same_model() -> None:
    answer = {"picks": [{"id": "book:/works/OL1W", "reason": "Free book."}]}
    model = ScriptedModel([tool_call("ResourcePicks", answer, "a")])
    picker = StrandsResourcePicker(model, "bedrock", "openai.gpt-oss-120b-1:0")

    result = picker.pick(request(), threading.Event())

    assert result.choices == [PickChoice(id="book:/works/OL1W", reason="Free book.")]
    assert picker.method == "strands"


def test_the_deterministic_picker_takes_one_of_each_kind() -> None:
    result = DeterministicResourcePicker().pick(request(), threading.Event())

    assert [c.id for c in result.choices] == [
        "video:abcdefghijk",
        "book:/works/OL1W",
        "article:501",
    ]
    assert (result.input_tokens, result.output_tokens) == (0, 0)


def test_the_in_memory_quota_counts_down() -> None:
    quota = InMemoryQuota(2)

    assert [quota.take(), quota.take(), quota.take()] == [True, True, False]


def test_empty_titles_and_unsafe_book_or_article_titles_are_dropped() -> None:
    untitled = {"items": [{"id": {"videoId": "abcdefghijk"}, "snippet": {"title": ""}}]}
    unsafe_book = {"results": [{"id": "/works/OL5W", "title": "Mail @someone", "source": "x"}]}
    unsafe_page = {"results": [{"id": "77", "title": "<script>", "source": "Wikipedia"}]}

    assert video_candidates(untitled) == []
    assert book_candidates(unsafe_book) == []
    assert article_candidates(unsafe_page) == []


def test_youtube_s_escaped_titles_are_unescaped_before_the_safety_check() -> None:
    escaped = {
        "items": [
            {
                "id": {"videoId": "abcdefghijk"},
                "snippet": {
                    "title": "AgentCore &amp; Strands: &#39;hands-on&#39;",
                    "channelTitle": "AWS &amp; Co",
                },
            },
            {
                "id": {"videoId": "lmnopqrstuv"},
                "snippet": {"title": "&lt;script&gt;alert(1)&lt;/script&gt;", "channelTitle": "X"},
            },
        ]
    }

    videos = video_candidates(escaped)

    assert [(v.title, v.source) for v in videos] == [
        ("AgentCore & Strands: 'hands-on'", "AWS & Co")
    ]
