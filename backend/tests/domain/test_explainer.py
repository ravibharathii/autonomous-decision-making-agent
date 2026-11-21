"""Unit tests for agent explanation, deterministic validation, and labelled fallback."""

import logging
import threading
from dataclasses import dataclass, field, replace

import pytest
from pydantic import ValidationError

from study_planner_api.domain import Curriculum, PlanRequest, StudyPlan, Topic
from study_planner_api.explainer import (
    PROMPT_VERSION,
    ActivityExplanation,
    CourseSearch,
    ExplainerOutputError,
    ExplainerOutputLimitError,
    ExplainerResult,
    ExplanationRequest,
    PlanExplanation,
    allocate_minutes,
    explain_plan,
)
from study_planner_api.planner import create_plan
from tests.doubles import material_service

NO_MATERIAL = material_service()

CURRICULUM = Curriculum(
    subject_id="test-subject",
    display_name="Test Subject",
    topics=(Topic("basics"), Topic("advanced", prerequisites=("basics",))),
)


def baseline() -> StudyPlan:
    """Return a deterministic two-topic plan with a 120-minute budget."""
    request = PlanRequest(
        subject_id="test-subject", goal="Pass the exam", weekly_minutes=60, target_weeks=2
    )
    return create_plan(request, CURRICULUM, "plan-1", "correlation-1")


def output(*items: tuple[str, int]) -> PlanExplanation:
    """Build structured agent output from (topic, weight) pairs."""
    return PlanExplanation(
        activities=[
            ActivityExplanation(topic_id=topic, explanation=f"Why {topic}", weight=weight)
            for topic, weight in items
        ]
    )


@dataclass
class StubExplainer:
    """Explainer test double that records requests and returns or raises a fixed outcome."""

    outcome: ExplainerResult | Exception
    provider: str = "stub"
    model_id: str = "stub-model"
    requests: list[ExplanationRequest] = field(default_factory=list)

    def explain(
        self, request: ExplanationRequest, cancel: threading.Event, search: CourseSearch
    ) -> ExplainerResult:
        self.requests.append(request)
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome


def test_valid_agent_output_produces_an_explained_agent_plan() -> None:
    explainer = StubExplainer(
        ExplainerResult(output(("basics", 1), ("advanced", 2)), input_tokens=11, output_tokens=7)
    )

    plan = explain_plan(baseline(), CURRICULUM, explainer, timeout_seconds=1, material=NO_MATERIAL)

    assert [(a.sequence, a.topic_id) for a in plan.activities] == [(1, "basics"), (2, "advanced")]
    assert [a.explanation for a in plan.activities] == ["Why basics", "Why advanced"]
    # 1 minute each, then the remaining 118 split 1:2 by largest remainder: 40 + 80 = 120.
    assert [a.suggested_minutes for a in plan.activities] == [40, 80]
    generation = plan.generation
    assert generation is not None
    assert generation.source == "agent"
    assert (generation.provider, generation.model_id) == ("stub", "stub-model")
    assert generation.prompt_version == PROMPT_VERSION == "plan_explainer_v3"
    assert (generation.input_tokens, generation.output_tokens) == (11, 7)
    assert generation.fallback_reason is None
    assert generation.latency_ms >= 0
    assert explainer.requests == [
        ExplanationRequest(
            subject_name="Test Subject",
            goal="Pass the exam",
            topic_ids=("basics", "advanced"),
            weekly_minutes=60,
            target_weeks=2,
        )
    ]


@pytest.mark.parametrize(
    ("agent_output", "reason"),
    [
        (output(("advanced", 5), ("basics", 5)), "topics_mismatch"),
        (output(("basics", 5)), "topics_mismatch"),
        (output(("basics", 5), ("advanced", 5), ("extra", 1)), "topics_mismatch"),
    ],
)
def test_invalid_agent_output_falls_back_to_the_labelled_baseline(
    agent_output: PlanExplanation, reason: str
) -> None:
    explainer = StubExplainer(ExplainerResult(agent_output, input_tokens=5, output_tokens=3))

    plan = explain_plan(baseline(), CURRICULUM, explainer, timeout_seconds=1, material=NO_MATERIAL)

    assert plan.activities == baseline().activities
    assert plan.generation is not None
    assert plan.generation.source == "baseline"
    assert plan.generation.fallback_reason == reason
    assert (plan.generation.input_tokens, plan.generation.output_tokens) == (5, 3)


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (ExplainerOutputError("not the schema"), "schema_invalid"),
        (ExplainerOutputLimitError("cut off"), "output_limit"),
        (RuntimeError("provider unavailable"), "model_error"),
    ],
)
def test_explainer_failures_fall_back_to_the_labelled_baseline(
    error: Exception, reason: str
) -> None:
    plan = explain_plan(
        baseline(), CURRICULUM, StubExplainer(error), timeout_seconds=1, material=NO_MATERIAL
    )

    assert plan.activities == baseline().activities
    assert plan.generation is not None
    assert plan.generation.source == "baseline"
    assert plan.generation.fallback_reason == reason
    assert plan.generation.input_tokens is None


def test_a_slow_explainer_times_out_is_cancelled_and_falls_back() -> None:
    cancelled = threading.Event()

    class SlowExplainer:
        provider = "slow"
        model_id = "slow-model"

        def explain(
            self, request: ExplanationRequest, cancel: threading.Event, search: CourseSearch
        ) -> ExplainerResult:
            if cancel.wait(5):
                cancelled.set()
            raise RuntimeError("cancelled")

    plan = explain_plan(
        baseline(), CURRICULUM, SlowExplainer(), timeout_seconds=0.05, material=NO_MATERIAL
    )

    assert plan.generation is not None
    assert plan.generation.fallback_reason == "timeout"
    assert cancelled.wait(1)


@pytest.mark.parametrize(
    "fields",
    [
        {"topic_id": "basics", "explanation": "", "weight": 5},
        {"topic_id": "basics", "explanation": "x" * 601, "weight": 5},
        {"topic_id": "basics", "explanation": "Why", "weight": 0},
        {"topic_id": "basics", "explanation": "Why", "weight": 11},
    ],
)
def test_activity_explanation_schema_rejects_unusable_values(fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        ActivityExplanation.model_validate(fields)


def test_fallback_logs_the_error_type_but_never_the_error_message(caplog: object) -> None:
    """Operators can see why the agent failed without leaking provider or learner text."""
    typed_caplog = caplog
    error = PermissionError("model not available for account 123456789012 goal=Pass")
    with typed_caplog.at_level(logging.WARNING, logger="study_planner_api"):
        explain_plan(
            baseline(), CURRICULUM, StubExplainer(error), timeout_seconds=1, material=NO_MATERIAL
        )

    messages = [record.message for record in typed_caplog.records]
    assert messages == [
        "explainer_fallback correlation_id=correlation-1 provider=stub model_id=stub-model "
        "reason=model_error error_type=PermissionError"
    ]


def test_a_budget_smaller_than_the_topic_count_skips_the_model_and_falls_back() -> None:
    tiny = replace(baseline(), weekly_minutes=1, target_weeks=1)
    explainer = StubExplainer(
        ExplainerResult(output(("basics", 1), ("advanced", 1)), input_tokens=1, output_tokens=1)
    )

    plan = explain_plan(tiny, CURRICULUM, explainer, timeout_seconds=1, material=NO_MATERIAL)

    assert explainer.requests == []
    assert plan.generation is not None
    assert plan.generation.source == "baseline"
    assert plan.generation.fallback_reason == "budget_too_small"


@pytest.mark.parametrize(
    ("weights", "budget", "expected"),
    [
        ((1, 1), 120, [60, 60]),
        ((1, 2), 120, [40, 80]),
        ((1, 1, 1), 100, [34, 33, 33]),
        ((1, 10, 10, 10, 10), 5, [1, 1, 1, 1, 1]),
        ((1, 10), 12, [2, 10]),
        ((3, 5, 2, 7, 1, 9), 2400, [267, 444, 178, 622, 90, 799]),
    ],
)
def test_minutes_are_allocated_deterministically_from_weights(
    weights: tuple[int, ...], budget: int, expected: list[int]
) -> None:
    """Every topic gets at least one minute and the total always equals the budget."""
    allocated = allocate_minutes(weights, budget)

    assert allocated == expected
    assert sum(allocated) == budget
    assert min(allocated) >= 1
