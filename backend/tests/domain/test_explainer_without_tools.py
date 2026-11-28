"""Slice 5e: a generated plan is explained with no tools: no course search, no AWS updates, no
citations (AC-04, D4)."""

import json
import threading

from study_planner_api.domain import Curriculum, PlanRequest, StudyPlan, Topic
from study_planner_api.explainer import (
    GENERATED_PROMPT_VERSION,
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
from study_planner_api.strands_explainer import StrandsPlanExplainer
from tests.scripted_model import ScriptedModel, tool_call

GENERATED = Curriculum(
    subject_id="generated-1",
    display_name="Kubernetes operators",
    topics=(
        Topic("kubernetes-basics", title="Kubernetes basics"),
        Topic("controllers", ("kubernetes-basics",), "Controllers"),
    ),
)


def baseline() -> StudyPlan:
    request = PlanRequest("generated-1", "Build an operator", 60, 2)
    return create_plan(request, GENERATED, "plan-1", "correlation-1")


class Recording:
    provider, model_id = "test", "test-model"

    def __init__(self) -> None:
        self.calls: list[tuple[ExplanationRequest, object, object]] = []

    def explain(
        self,
        request: ExplanationRequest,
        cancel: threading.Event,
        search: CourseSearch | None,
        updates: UpdatesLookup | None = None,
    ) -> ExplainerResult:
        self.calls.append((request, search, updates))
        activities = [
            ActivityExplanation(topic_id=t, explanation="Why", weight=1) for t in request.topic_ids
        ]
        return ExplainerResult(PlanExplanation(activities=activities), 300, 90, 1)


def test_without_material_the_explainer_gets_no_search_no_updates_and_the_titles() -> None:
    explainer = Recording()

    plan = explain_plan(baseline(), GENERATED, explainer, 5, material=None)

    request, search, updates = explainer.calls[0]
    assert search is None and updates is None
    assert request.topic_titles == ("Kubernetes basics", "Controllers")
    generation = plan.generation
    assert generation is not None
    assert (generation.source, generation.prompt_version) == ("agent", GENERATED_PROMPT_VERSION)
    assert generation.searches == 0
    assert all(not a.citations and not a.updates for a in plan.activities)


def test_a_citation_without_any_search_rejects_the_answer() -> None:
    class Citing(Recording):
        def explain(self, request, cancel, search, updates=None):  # type: ignore[no-untyped-def]
            result = super().explain(request, cancel, search, updates)
            result.explanation.activities[0].citations = ["chunk-1"]
            return result

    plan = explain_plan(baseline(), GENERATED, Citing(), 5, material=None)

    assert plan.generation is not None
    assert plan.generation.fallback_reason == "citation_invalid"


def test_the_fake_explainer_writes_no_citations_without_a_search() -> None:
    plan = explain_plan(baseline(), GENERATED, FakePlanExplainer(), 5, material=None)

    assert plan.generation is not None and plan.generation.source == "agent"
    assert all(not a.citations for a in plan.activities)


def test_the_strands_explainer_gets_no_tools_and_the_no_tools_prompt() -> None:
    answer = {
        "activities": [
            {"topic_id": "kubernetes-basics", "explanation": "First.", "weight": 1},
            {"topic_id": "controllers", "explanation": "Then.", "weight": 2},
        ]
    }
    model = ScriptedModel([tool_call("PlanExplanation", answer, "a")])
    explainer = StrandsPlanExplainer(model, "bedrock", "m")

    plan = explain_plan(baseline(), GENERATED, explainer, 5, material=None)

    assert plan.generation is not None and plan.generation.source == "agent"
    request = model.requests[0]
    assert request["tools"] == ["PlanExplanation"]
    assert request["system_prompt"].startswith(f"# {GENERATED_PROMPT_VERSION}")
    prompt = request["messages"][0]["content"][0]["text"]
    payload = json.loads(prompt.split("\n", 1)[1])
    assert payload["topic_titles"] == {
        "kubernetes-basics": "Kubernetes basics",
        "controllers": "Controllers",
    }


def test_a_curated_plan_still_gets_the_search_and_no_titles() -> None:
    explainer = Recording()

    explain_plan(baseline(), GENERATED, explainer, 5, material=_Empty())

    request, search, _ = explainer.calls[0]
    assert isinstance(search, CourseSearch)
    assert request.topic_titles == ()


class _Empty:
    def search(self, subject_id: str, query: str, limit: int) -> list[object]:
        return []
