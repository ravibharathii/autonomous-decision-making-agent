"""Unit tests for deterministic curriculum planning."""

import pytest

from study_planner_api.domain import Curriculum, CurriculumError, PlanRequest, Topic
from study_planner_api.planner import create_plan


def request() -> PlanRequest:
    """Return the standard valid request."""
    return PlanRequest(
        subject_id="test-subject",
        goal="Learn the subject",
        weekly_minutes=60,
        target_weeks=2,
    )


def test_create_plan_orders_topics_after_their_prerequisites() -> None:
    """Topological planning respects dependencies rather than source order."""
    curriculum = Curriculum(
        subject_id="test-subject",
        display_name="Test subject",
        topics=(
            Topic("advanced", prerequisites=("foundation",)),
            Topic("foundation"),
        ),
    )

    plan = create_plan(request(), curriculum, "plan-1", "correlation-1")

    assert [activity.topic_id for activity in plan.activities] == ["foundation", "advanced"]
    assert [activity.sequence for activity in plan.activities] == [1, 2]
    assert plan.version == 1
    assert plan.status == "active"


def test_create_plan_rejects_missing_prerequisite() -> None:
    """A curriculum cannot reference an unknown topic."""
    curriculum = Curriculum(
        subject_id="test-subject",
        display_name="Test subject",
        topics=(Topic("advanced", prerequisites=("missing",)),),
    )

    with pytest.raises(CurriculumError, match="missing prerequisite"):
        create_plan(request(), curriculum, "plan-1", "correlation-1")


def test_create_plan_rejects_dependency_cycle() -> None:
    """A cyclic curriculum has no valid learning order."""
    curriculum = Curriculum(
        subject_id="test-subject",
        display_name="Test subject",
        topics=(
            Topic("one", prerequisites=("two",)),
            Topic("two", prerequisites=("one",)),
        ),
    )

    with pytest.raises(CurriculumError, match="dependency cycle"):
        create_plan(request(), curriculum, "plan-1", "correlation-1")


def test_create_plan_rejects_duplicate_topic_ids() -> None:
    """Topic identifiers are unique inside one curriculum version."""
    curriculum = Curriculum(
        subject_id="test-subject",
        display_name="Test subject",
        topics=(Topic("duplicate"), Topic("duplicate")),
    )

    with pytest.raises(CurriculumError, match="duplicate topic"):
        create_plan(request(), curriculum, "plan-1", "correlation-1")
