"""Slice 3c: the bounded course search and citation validation around the agent loop."""

import threading
from dataclasses import dataclass, field
from typing import Any

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import ValidationError

from study_planner_api.course_material import CourseMaterialError
from study_planner_api.domain import Citation, Curriculum, PlanRequest, StudyPlan, Topic
from study_planner_api.explainer import (
    MAX_CITATIONS_PER_TOPIC,
    MAX_MODEL_TURNS,
    MAX_SEARCHES,
    SEARCH_RESULT_LIMIT,
    ActivityExplanation,
    CourseSearch,
    ExplainerResult,
    ExplainerTurnLimitError,
    ExplanationRequest,
    PlanExplanation,
    RetrievalError,
    explain_plan,
)
from study_planner_api.planner import create_plan
from tests.doubles import FailingRetriever, FakeRetriever, chunk, material_service

CURRICULUM = Curriculum(
    subject_id="test-subject",
    display_name="Test Subject",
    topics=(Topic("basics"), Topic("advanced", prerequisites=("basics",))),
)


def baseline() -> StudyPlan:
    request = PlanRequest(
        subject_id="test-subject", goal="Pass the exam", weekly_minutes=60, target_weeks=2
    )
    return create_plan(request, CURRICULUM, "plan-1", "correlation-1")


def answer(basics: list[str], advanced: list[str]) -> PlanExplanation:
    return PlanExplanation(
        activities=[
            ActivityExplanation(topic_id="basics", explanation="Why", weight=1, citations=basics),
            ActivityExplanation(
                topic_id="advanced", explanation="Why", weight=1, citations=advanced
            ),
        ]
    )


@dataclass
class SearchingExplainer:
    """Runs the given queries through the plan's search, then returns a fixed answer."""

    output: PlanExplanation | Exception
    queries: list[str] = field(default_factory=lambda: ["runtime"])
    provider: str = "stub"
    model_id: str = "stub-model"
    seen: list[CourseSearch] = field(default_factory=list)

    def explain(
        self, request: ExplanationRequest, cancel: threading.Event, search: CourseSearch
    ) -> ExplainerResult:
        self.seen.append(search)
        for query in self.queries:
            try:
                search(query)
            except RetrievalError:
                pass  # Strands hands a tool error back to the model, which may still answer.
        if isinstance(self.output, Exception):
            raise self.output
        return ExplainerResult(self.output, 30, 10, model_turns=2)


def plan_with(retriever: Any, explainer: SearchingExplainer) -> StudyPlan:
    material = material_service(retriever)
    return explain_plan(baseline(), CURRICULUM, explainer, timeout_seconds=1, material=material)


def test_the_limits_are_fixed_in_code() -> None:
    assert (MAX_MODEL_TURNS, MAX_SEARCHES, SEARCH_RESULT_LIMIT, MAX_CITATIONS_PER_TOPIC) == (
        4,
        3,
        5,
        3,
    )


def test_search_fixes_the_subject_and_limit_and_records_what_it_returned() -> None:
    retriever = FakeRetriever([chunk(f"c{n}") for n in range(8)])
    search = CourseSearch(material_service(retriever), "test-subject")

    results = search("runtime sessions")

    assert retriever.calls == [("runtime sessions", "test-subject", SEARCH_RESULT_LIMIT)]
    assert [item.chunk_id for item in results] == ["c0", "c1", "c2", "c3", "c4"]
    assert set(search.retrieved) == {"c0", "c1", "c2", "c3", "c4"}
    assert (search.searches, search.failed) == (1, False)


def test_search_traces_query_chunk_ids_and_scores(spans: InMemorySpanExporter) -> None:
    retriever = FakeRetriever([chunk("c1", score=0.62), chunk("c2", score=0.5)])
    CourseSearch(material_service(retriever), "test-subject")("gateway tools")

    span = next(s for s in spans.get_finished_spans() if s.name == "retrieval.search")
    attributes = dict(span.attributes or {})
    assert attributes["retrieval.query"] == "gateway tools"
    assert attributes["retrieval.subject_id"] == "test-subject"
    assert attributes["retrieval.chunk_ids"] == ("c1", "c2")
    assert attributes["retrieval.scores"] == (0.62, 0.5)


def test_an_invalid_query_is_reported_to_the_model_not_counted_as_a_retrieval_failure() -> None:
    search = CourseSearch(material_service(), "test-subject")

    with pytest.raises(CourseMaterialError):
        search("x" * 501)

    assert search.failed is False


def test_a_retriever_failure_marks_the_search_failed() -> None:
    search = CourseSearch(material_service(FailingRetriever()), "test-subject")

    with pytest.raises(RetrievalError):
        search("runtime")

    assert search.failed is True


def test_the_explainer_gets_a_search_bound_to_the_plans_subject() -> None:
    retriever = FakeRetriever([chunk("c1")])
    explainer = SearchingExplainer(answer([], []))

    plan_with(retriever, explainer)

    assert retriever.calls == [("runtime", "test-subject", SEARCH_RESULT_LIMIT)]


def test_valid_citations_are_kept_with_their_source_details() -> None:
    retriever = FakeRetriever([chunk("c1", "Runtime"), chunk("c2", "Gateway")])
    explainer = SearchingExplainer(answer(["c1", "c2", "c1"], []))

    plan = plan_with(retriever, explainer)

    assert plan.generation is not None
    assert plan.generation.source == "agent"
    assert (plan.generation.searches, plan.generation.model_turns) == (1, 2)
    assert plan.activities[0].citations == (
        Citation(
            chunk_id="c1",
            source_id="source-runtime",
            title="Runtime",
            official_url="https://docs.example.com/runtime",
            version="2026-11",
        ),
        Citation(
            chunk_id="c2",
            source_id="source-gateway",
            title="Gateway",
            official_url="https://docs.example.com/gateway",
            version="2026-11",
        ),
    )
    assert plan.activities[1].citations == ()


def test_a_subject_without_material_still_gets_uncited_explanations() -> None:
    plan = plan_with(FakeRetriever([]), SearchingExplainer(answer([], [])))

    assert plan.generation is not None
    assert plan.generation.source == "agent"
    assert all(activity.citations == () for activity in plan.activities)


def test_a_citation_that_was_not_retrieved_in_this_run_rejects_the_answer() -> None:
    retriever = FakeRetriever([chunk("c1")])

    plan = plan_with(retriever, SearchingExplainer(answer(["c1"], ["invented"])))

    assert plan.activities == baseline().activities
    assert plan.generation is not None
    assert plan.generation.source == "baseline"
    assert plan.generation.fallback_reason == "citation_invalid"
    assert plan.generation.searches == 1


def test_a_retrieval_failure_falls_back_even_if_the_model_answers() -> None:
    plan = plan_with(FailingRetriever(), SearchingExplainer(answer([], [])))

    assert plan.generation is not None
    assert plan.generation.source == "baseline"
    assert plan.generation.fallback_reason == "retrieval_error"


def test_hitting_the_turn_limit_falls_back() -> None:
    explainer = SearchingExplainer(ExplainerTurnLimitError("too many turns"))

    plan = plan_with(FakeRetriever([chunk("c1")]), explainer)

    assert plan.generation is not None
    assert plan.generation.fallback_reason == "turn_limit"
    assert plan.generation.searches == 1


def test_validation_span_records_searches_turns_and_citations(
    spans: InMemorySpanExporter,
) -> None:
    plan_with(FakeRetriever([chunk("c1")]), SearchingExplainer(answer(["c1"], ["c1"])))

    span = next(s for s in spans.get_finished_spans() if s.name == "plan.validate")
    attributes = dict(span.attributes or {})
    assert attributes["agent.searches"] == 1
    assert attributes["agent.model_turns"] == 2
    assert attributes["plan.cited_chunk_ids"] == ("c1",)
    assert attributes["plan.source"] == "agent"


@pytest.mark.parametrize(
    "citations",
    [["a", "b", "c", "d"], [""], ["x" * 201]],
)
def test_citation_schema_limits(citations: list[str]) -> None:
    with pytest.raises(ValidationError):
        ActivityExplanation(topic_id="t", explanation="Why", weight=1, citations=citations)


def test_citations_default_to_none() -> None:
    assert ActivityExplanation(topic_id="t", explanation="Why", weight=1).citations == []
