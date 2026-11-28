"""Slice 4c: a revision freezes finished topics, re-plans the rest and says what changed."""

import threading
from dataclasses import replace

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.curricula import AWS_BEDROCK_AGENTCORE
from study_planner_api.domain import (
    ConstraintChange,
    FocusMetadata,
    PlanRequest,
    StudyPlan,
    TopicMinutesChange,
    TopicProgress,
)
from study_planner_api.explainer import (
    CourseSearch,
    ExplainerResult,
    ExplanationRequest,
    explain_plan,
)
from study_planner_api.fake_explainer import FakePlanExplainer
from study_planner_api.planner import create_plan
from study_planner_api.revision import (
    NothingLeftError,
    RevisionChanges,
    changed_constraints,
    revise_plan,
)
from tests.doubles import material_service

NOW = "2026-11-21T12:00:00.000Z"


def explained_plan(**done: str) -> StudyPlan:
    """Version 1 of a five-topic plan, explained by the fake agent: 300 x 8 = 2400 min, 480 each."""
    request = PlanRequest("aws-bedrock-agentcore", "Ship an agent", 300, 8)
    # The original five-topic chain (Slice 5d: the whole subject now has nine topics).
    plan = create_plan(
        request,
        AWS_BEDROCK_AGENTCORE,
        "plan-1",
        "correlation-1",
        focus_topic_id="agentcore-runtime",
    )
    plan = explain_plan(plan, AWS_BEDROCK_AGENTCORE, FakePlanExplainer(), 5, material_service())
    progress = tuple(
        TopicProgress(topic.replace("_", "-"), status, NOW) for topic, status in done.items()
    )
    return replace(plan, learner_id="learner-1", created_at=NOW, progress=progress)


def revise(plan: StudyPlan, changes: RevisionChanges, explainer: object = None) -> StudyPlan:
    return revise_plan(
        plan,
        changes,
        AWS_BEDROCK_AGENTCORE,
        explainer or FakePlanExplainer(),  # type: ignore[arg-type]
        5,
        material_service(),
        "correlation-2",
        NOW,
    )


def test_only_real_changes_count() -> None:
    plan = explained_plan()

    assert (
        changed_constraints(plan, RevisionChanges(weekly_minutes=300, goal="Ship an agent")) == ()
    )
    assert changed_constraints(
        plan, RevisionChanges(weekly_minutes=120, target_weeks=6, goal="Deploy to Runtime")
    ) == (
        ConstraintChange("weekly_minutes", "300", "120"),
        ConstraintChange("target_weeks", "8", "6"),
        ConstraintChange("goal", "Ship an agent", "Deploy to Runtime"),
    )


def test_a_revision_is_the_next_version_with_new_constraints() -> None:
    plan = explained_plan()

    revised = revise(plan, RevisionChanges(weekly_minutes=120, reason="Less time now"))

    assert (revised.version, revised.latest_version) == (2, 2)
    assert (revised.plan_id, revised.learner_id, revised.subject_id) == (
        "plan-1",
        "learner-1",
        "aws-bedrock-agentcore",
    )
    assert revised.correlation_id == "correlation-2"
    assert (revised.weekly_minutes, revised.target_weeks, revised.goal) == (120, 8, "Ship an agent")
    assert revised.created_at == NOW
    assert revised.reason == "Less time now"
    assert revised.generation is not None and revised.generation.source == "agent"
    assert sum(a.suggested_minutes or 0 for a in revised.activities) == 120 * 8
    assert plan.version == 1  # the previous version object is untouched


def test_done_topics_are_frozen_and_only_the_rest_is_replanned(
    spans: InMemorySpanExporter,
) -> None:
    plan = explained_plan(agent_fundamentals="done", strands_fundamentals="in_progress")

    revised = revise(plan, RevisionChanges(weekly_minutes=120))

    assert revised.activities[0] == plan.activities[0]
    assert [a.sequence for a in revised.activities] == [1, 2, 3, 4, 5]
    assert sum(a.suggested_minutes or 0 for a in revised.activities[1:]) == 120 * 8
    assert revised.what_changed is not None
    assert revised.what_changed.frozen_topics == ("agent-fundamentals",)
    assert revised.what_changed.constraints == (ConstraintChange("weekly_minutes", "300", "120"),)
    assert revised.what_changed.topics == tuple(
        TopicMinutesChange(topic, 480, 240)
        for topic in (
            "strands-fundamentals",
            "bedrock-models",
            "tools-and-mcp",
            "agentcore-runtime",
        )
    )
    freeze = next(s for s in spans.get_finished_spans() if s.name == "plan.freeze")
    assert freeze.attributes is not None
    assert freeze.attributes["plan.frozen_topic_ids"] == ("agent-fundamentals",)
    assert any(s.name == "plan.diff" for s in spans.get_finished_spans())


def test_unchanged_minutes_are_not_listed() -> None:
    plan = explained_plan()

    revised = revise(plan, RevisionChanges(reason="Focus on deployment"))

    assert revised.what_changed is not None
    assert revised.what_changed.constraints == ()
    assert revised.what_changed.topics == ()
    assert revised.what_changed.frozen_topics == ()


def test_the_reason_reaches_the_agent_as_untrusted_data() -> None:
    seen: list[ExplanationRequest] = []

    class Recording(FakePlanExplainer):
        def explain(
            self, request: ExplanationRequest, cancel: threading.Event, search: CourseSearch
        ) -> ExplainerResult:
            seen.append(request)
            return super().explain(request, cancel, search)

    plan = explained_plan(agent_fundamentals="done")

    revise(
        plan, RevisionChanges(goal="Deploy to Runtime", reason="Focus on deployment"), Recording()
    )

    assert seen[0].revision_reason == "Focus on deployment"
    assert seen[0].goal == "Deploy to Runtime"
    assert seen[0].topic_ids == (
        "strands-fundamentals",
        "bedrock-models",
        "tools-and-mcp",
        "agentcore-runtime",
    )


def test_a_failed_agent_still_makes_a_labelled_baseline_version() -> None:
    plan = explained_plan(agent_fundamentals="done")

    revised = revise(plan, RevisionChanges(goal="Ship it #fail-agent"))

    assert revised.version == 2
    assert revised.generation is not None
    assert (revised.generation.source, revised.generation.fallback_reason) == (
        "baseline",
        "model_error",
    )
    assert revised.activities[0] == plan.activities[0]
    assert all(a.suggested_minutes is None for a in revised.activities[1:])
    assert revised.what_changed is not None
    assert revised.what_changed.topics[0] == TopicMinutesChange("strands-fundamentals", 480, None)


def test_a_finished_plan_has_nothing_left_to_replan() -> None:
    done = {topic.topic_id.replace("-", "_"): "done" for topic in AWS_BEDROCK_AGENTCORE.topics}

    with pytest.raises(NothingLeftError):
        revise(explained_plan(**done), RevisionChanges(weekly_minutes=60))


def focus_on(topic_id: str) -> FocusMetadata:
    return FocusMetadata(topic_id, "New goal.", "agent", "native", "bedrock", "m", 900)


def test_a_new_goal_s_focus_keeps_done_topics_adds_the_new_path_and_drops_the_rest() -> None:
    plan = explained_plan(agent_fundamentals="done", strands_fundamentals="done")
    new_goal = RevisionChanges(goal="Now add memory to my agent")

    revised = revise_plan(
        plan,
        new_goal,
        AWS_BEDROCK_AGENTCORE,
        FakePlanExplainer(),
        5,
        material_service(),
        "correlation-2",
        NOW,
        focus=focus_on("agentcore-memory"),
    )

    assert [a.topic_id for a in revised.activities] == [
        "agent-fundamentals",
        "strands-fundamentals",
        "bedrock-models",
        "agentcore-memory",
    ]
    assert [a.sequence for a in revised.activities] == [1, 2, 3, 4]
    assert revised.activities[0] == replace(plan.activities[0], sequence=1)  # frozen, unchanged
    assert [t.topic_id for t in revised.topics] == [a.topic_id for a in revised.activities]
    assert revised.focus == focus_on("agentcore-memory")
    assert revised.what_changed is not None
    assert revised.what_changed.topics_added == ("agentcore-memory",)
    assert revised.what_changed.topics_removed == ("tools-and-mcp", "agentcore-runtime")
    assert revised.what_changed.frozen_topics == ("agent-fundamentals", "strands-fundamentals")


def test_a_done_topic_off_the_new_path_stays_in_the_plan() -> None:
    plan = explained_plan(agent_fundamentals="done", tools_and_mcp="done")

    revised = revise_plan(
        plan,
        RevisionChanges(goal="Memory"),
        AWS_BEDROCK_AGENTCORE,
        FakePlanExplainer(),
        5,
        material_service(),
        "c2",
        NOW,
        focus=focus_on("agentcore-memory"),
    )

    ids = [a.topic_id for a in revised.activities]
    assert "tools-and-mcp" in ids and ids[-1] == "agentcore-memory"
    assert revised.what_changed is not None
    assert "tools-and-mcp" not in revised.what_changed.topics_removed


def test_without_a_new_focus_the_topics_and_focus_are_kept() -> None:
    plan = replace(explained_plan(), focus=focus_on("agentcore-runtime"))

    revised = revise(plan, RevisionChanges(weekly_minutes=120))

    assert [t.topic_id for t in revised.topics] == [t.topic_id for t in plan.topics]
    assert revised.focus == plan.focus
    assert revised.what_changed is not None and revised.what_changed.topics_added == ()


def test_a_new_path_with_everything_already_done_has_nothing_left() -> None:
    plan = explained_plan(agent_fundamentals="done")

    with pytest.raises(NothingLeftError):
        revise_plan(
            plan,
            RevisionChanges(goal="Basics only"),
            AWS_BEDROCK_AGENTCORE,
            FakePlanExplainer(),
            5,
            material_service(),
            "c2",
            NOW,
            focus=focus_on("agent-fundamentals"),
        )
