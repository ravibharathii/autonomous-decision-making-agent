"""Slice 5a: recent AWS updates as a second, bounded, checked tool (AC-04)."""

import json
import threading
from typing import Any

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.domain import AwsUpdate, Curriculum, PlanRequest, StudyPlan, Topic
from study_planner_api.explainer import (
    ActivityExplanation,
    CourseSearch,
    ExplainerResult,
    ExplanationRequest,
    PlanExplanation,
    UpdatesLookup,
    explain_plan,
)
from study_planner_api.fake_explainer import FakePlanExplainer
from study_planner_api.planner import create_plan
from study_planner_api.strands_explainer import (
    UPDATES_LIMIT_MESSAGE,
    StrandsPlanExplainer,
    load_prompt,
)
from tests.doubles import material_service
from tests.scripted_model import ScriptedModel, tool_call

CURRICULUM = Curriculum("test-subject", "Test Subject", (Topic("basics"),))
UPDATE = {
    "update_id": "upd-111111111111",
    "title": "AgentCore Memory adds metadata",
    "url": "https://aws.amazon.com/about-aws/whats-new/a/",
    "published": "2026-11-20",
    "summary": "Long-term memory.",
}


class FakeTools:
    """The tool gateway port: records calls, returns a fixed result or raises."""

    def __init__(self, result: Any = None, error: Exception | None = None) -> None:
        self.result = result if result is not None else {"results": [UPDATE]}
        self.error = error
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.calls.append((tool, arguments))
        if self.error:
            raise self.error
        return dict(self.result)


def plan() -> StudyPlan:
    request = PlanRequest("test-subject", "Learn agent memory", 60, 2)
    return create_plan(request, CURRICULUM, "plan-1", "correlation-1")


class Answering:
    """An explainer that looks up updates once, then cites the given update IDs."""

    provider = "stub"
    model_id = "stub"

    def __init__(self, update_ids: list[str], look: bool = True) -> None:
        self.update_ids = update_ids
        self.look = look

    def explain(
        self,
        request: ExplanationRequest,
        cancel: threading.Event,
        search: CourseSearch,
        updates: UpdatesLookup | None = None,
    ) -> ExplainerResult:
        if self.look and updates is not None:
            updates("agent memory")
        item = ActivityExplanation(
            topic_id="basics", explanation="Why", weight=1, updates=self.update_ids
        )
        return ExplainerResult(PlanExplanation(activities=[item]), 10, 5)


def explain(explainer: Any, tools: FakeTools | None) -> StudyPlan:
    return explain_plan(plan(), CURRICULUM, explainer, 5, material_service(), tools=tools)


def test_the_lookup_records_what_it_returned(spans: InMemorySpanExporter) -> None:
    tools = FakeTools()
    lookup = UpdatesLookup(tools)

    shown = lookup("AgentCore memory")

    assert tools.calls == [("aws_whats_new", {"query": "AgentCore memory"})]
    assert shown == [UPDATE]
    assert lookup.lookups == 1 and not lookup.failed
    assert lookup.returned == {
        "upd-111111111111": AwsUpdate(
            "upd-111111111111",
            "AgentCore Memory adds metadata",
            "https://aws.amazon.com/about-aws/whats-new/a/",
            "2026-11-20",
        )
    }
    span = next(s for s in spans.get_finished_spans() if s.name == "updates.lookup")
    assert span.attributes is not None
    assert span.attributes["updates.query.content"] == "AgentCore memory"
    assert span.attributes["updates.ids"] == ("upd-111111111111",)


@pytest.mark.parametrize(
    "tools", [FakeTools(error=ConnectionError("down")), FakeTools({"error": "feed unavailable"})]
)
def test_a_failed_lookup_returns_nothing_and_is_marked(tools: FakeTools) -> None:
    lookup = UpdatesLookup(tools)

    assert lookup("agents") == []
    assert lookup.failed and lookup.returned == {}


def test_cited_updates_are_stored_on_the_activity(spans: InMemorySpanExporter) -> None:
    explained = explain(Answering(["upd-111111111111"]), FakeTools())

    assert explained.generation is not None and explained.generation.source == "agent"
    assert explained.activities[0].updates == (
        AwsUpdate(
            "upd-111111111111",
            "AgentCore Memory adds metadata",
            "https://aws.amazon.com/about-aws/whats-new/a/",
            "2026-11-20",
        ),
    )
    validate = next(s for s in spans.get_finished_spans() if s.name == "plan.validate")
    assert validate.attributes is not None
    assert validate.attributes["plan.update_ids"] == ("upd-111111111111",)


@pytest.mark.parametrize(
    ("explainer", "tools"),
    [
        (Answering(["upd-invented"]), FakeTools()),
        (Answering(["upd-111111111111"], look=False), FakeTools()),
        (Answering(["upd-111111111111"]), None),
    ],
)
def test_an_update_the_tool_did_not_return_falls_back(explainer: Any, tools: Any) -> None:
    explained = explain(explainer, tools)

    assert explained.generation is not None
    assert (explained.generation.source, explained.generation.fallback_reason) == (
        "baseline",
        "update_invalid",
    )


def test_a_feed_failure_is_not_a_fallback() -> None:
    explained = explain(Answering([]), FakeTools(error=ConnectionError("down")))

    assert explained.generation is not None and explained.generation.source == "agent"
    assert explained.activities[0].updates == ()


def test_at_most_two_updates_per_topic() -> None:
    with pytest.raises(ValueError):
        ActivityExplanation(topic_id="basics", explanation="Why", weight=1, updates=["a", "b", "c"])


def test_the_fake_explainer_attaches_the_first_update_to_the_first_topic() -> None:
    explained = explain(FakePlanExplainer(), FakeTools())

    assert [u.update_id for u in explained.activities[0].updates] == ["upd-111111111111"]


def updates_call(query: str, call_id: str) -> dict[str, Any]:
    return tool_call("recent_aws_updates", {"query": query}, call_id)


def final(update_ids: list[str]) -> dict[str, Any]:
    activity = {"topic_id": "basics", "explanation": "Why", "weight": 5, "updates": update_ids}
    return tool_call("PlanExplanation", {"activities": [activity]}, "answer")


def run_loop(turns: list[Any], tools: FakeTools) -> tuple[ExplainerResult, ScriptedModel]:
    model = ScriptedModel(turns)
    explainer = StrandsPlanExplainer(model=model, provider="scripted", model_id="scripted")
    request = ExplanationRequest("Test Subject", "Learn agent memory", ("basics",), 60, 2)
    search = CourseSearch(material_service(), "test-subject")
    return explainer.explain(request, threading.Event(), search, UpdatesLookup(tools)), model


def test_the_agent_looks_up_updates_once_and_cites_them() -> None:
    tools = FakeTools()

    result, model = run_loop(
        [updates_call("agent memory", "u1"), final(["upd-111111111111"])], tools
    )

    assert result.explanation.activities[0].updates == ["upd-111111111111"]
    assert model.requests[0]["tools"] == [
        "search_course_material",
        "recent_aws_updates",
        "PlanExplanation",
    ]
    last = model.requests[1]["messages"][-1]["content"]
    shown = json.loads(last[0]["toolResult"]["content"][0]["text"])
    assert [u["update_id"] for u in shown["updates"]] == ["upd-111111111111"]
    assert set(shown["updates"][0]) == {"update_id", "title", "published", "summary"}
    assert "untrusted" in shown["note"]


def test_a_second_lookup_is_cancelled_and_the_model_is_told() -> None:
    tools = FakeTools()

    _, model = run_loop([[updates_call("a", "u1"), updates_call("b", "u2")], final([])], tools)

    assert len(tools.calls) == 1
    assert UPDATES_LIMIT_MESSAGE in json.dumps(model.requests[1]["messages"][-1])


def test_without_the_lookup_the_agent_has_only_the_search_tool() -> None:
    model = ScriptedModel([final([])])
    explainer = StrandsPlanExplainer(model=model, provider="scripted", model_id="scripted")
    request = ExplanationRequest("Test Subject", "Goal", ("basics",), 60, 2)

    explainer.explain(request, threading.Event(), CourseSearch(material_service(), "test-subject"))

    assert model.requests[0]["tools"] == ["search_course_material", "PlanExplanation"]


def test_the_prompt_describes_the_updates_tool() -> None:
    prompt = load_prompt()

    assert prompt.startswith("# plan_explainer_v5")
    assert "recent_aws_updates" in prompt and "update_id" in prompt
    assert "at most once" in prompt


def test_the_agent_is_told_when_updates_are_unavailable() -> None:
    tools = FakeTools(error=ConnectionError("down"))

    result, model = run_loop([updates_call("agents", "u1"), final([])], tools)

    shown = model.requests[1]["messages"][-1]["content"][0]["toolResult"]["content"][0]["text"]
    assert "unavailable" in json.loads(shown)["note"]
    assert result.explanation.activities[0].updates == []
