"""Plan revision (Slice 4c): a new immutable version that freezes finished topics, re-plans the
rest with the Slice 3c agent loop, and records what changed (computed here, never by the model)."""

from dataclasses import dataclass, replace

from opentelemetry import trace

from study_planner_api.domain import (
    ConstraintChange,
    Curriculum,
    FocusMetadata,
    PlanActivity,
    StudyPlan,
    TopicMinutesChange,
    WhatChanged,
)
from study_planner_api.explainer import PlanExplainer, Searcher, ToolGateway, explain_plan
from study_planner_api.guardrail import OFF, Guard
from study_planner_api.planner import path_topic_ids, plan_topics, topics_of

MAX_VERSIONS = 20  # keeps a plan's partition small: about 7 items per version
REASON_MAX_LENGTH = 280

tracer = trace.get_tracer("study_planner_api")


class NothingLeftError(ValueError):
    """Every topic is done, so there is nothing to re-plan."""


@dataclass(frozen=True)
class RevisionChanges:
    """What the learner asked to change. None means "keep the current value"."""

    weekly_minutes: int | None = None
    target_weeks: int | None = None
    goal: str | None = None
    reason: str | None = None


def changed_constraints(plan: StudyPlan, changes: RevisionChanges) -> tuple[ConstraintChange, ...]:
    """The constraints that really change; asking for the current value is not a change."""
    pairs = (
        ("weekly_minutes", plan.weekly_minutes, changes.weekly_minutes),
        ("target_weeks", plan.target_weeks, changes.target_weeks),
        ("goal", plan.goal, changes.goal),
    )
    return tuple(
        ConstraintChange(field, str(before), str(after))
        for field, before, after in pairs
        if after is not None and after != before
    )


def _diff(previous: StudyPlan, revised: StudyPlan, frozen: tuple[str, ...]) -> WhatChanged:
    before = {activity.topic_id: activity.suggested_minutes for activity in previous.activities}
    after = {activity.topic_id for activity in revised.activities}
    return WhatChanged(
        constraints=changed_constraints(
            previous,
            RevisionChanges(revised.weekly_minutes, revised.target_weeks, revised.goal),
        ),
        topics=tuple(
            TopicMinutesChange(activity.topic_id, before.get(activity.topic_id), minutes)
            for activity in revised.activities
            if activity.topic_id not in frozen
            and (minutes := activity.suggested_minutes) != before.get(activity.topic_id)
        ),
        frozen_topics=frozen,
        topics_added=tuple(a.topic_id for a in revised.activities if a.topic_id not in before),
        topics_removed=tuple(a.topic_id for a in previous.activities if a.topic_id not in after),
    )


def revise_plan(
    current: StudyPlan,
    changes: RevisionChanges,
    curriculum: Curriculum,
    explainer: PlanExplainer,
    timeout_seconds: float,
    material: Searcher | None,
    correlation_id: str,
    now: str,
    tools: ToolGateway | None = None,
    focus: FocusMetadata | None = None,
    guard: Guard = OFF,
) -> StudyPlan:
    """Return version current.version + 1. The caller stores it; current is never changed.

    With a new focus (Slice 5d: the goal changed), the path becomes the new focus's path plus
    every done topic; topics not done and off the new path are dropped. A generated subject
    (Slice 5e) passes no material and no tools: the stored topics are never regenerated.
    """
    done = {progress.topic_id for progress in current.progress if progress.status == "done"}
    current_ids = [a.topic_id for a in current.activities]
    topic_ids = current_ids
    if focus is not None:
        new_path = set(path_topic_ids(curriculum, focus.topic_id))
        wanted = new_path | (done & set(current_ids))
        order = path_topic_ids(curriculum, "whole_subject")
        topic_ids = [t for t in order if t in wanted] + [
            t for t in current_ids if t in wanted and t not in order
        ]
    sequence = {topic_id: index for index, topic_id in enumerate(topic_ids, start=1)}
    with tracer.start_as_current_span("plan.freeze") as span:
        frozen = tuple(
            replace(a, sequence=sequence[a.topic_id])
            for a in current.activities
            if a.topic_id in done and a.topic_id in sequence
        )
        remaining = tuple(
            PlanActivity(sequence=sequence[t], topic_id=t) for t in topic_ids if t not in done
        )
        span.set_attribute("plan.frozen_topic_ids", [a.topic_id for a in frozen])
        span.set_attribute("plan.remaining_topics", len(remaining))
    if not remaining:
        raise NothingLeftError(current.plan_id)
    constrained = replace(
        current,
        correlation_id=correlation_id,
        weekly_minutes=changes.weekly_minutes or current.weekly_minutes,
        target_weeks=changes.target_weeks or current.target_weeks,
        goal=changes.goal or current.goal,
        activities=remaining,
        generation=None,
        topics=(
            plan_topics(curriculum, topic_ids)
            if focus is not None
            else topics_of(current, curriculum)
        ),
        focus=focus or current.focus,
    )
    explained = explain_plan(
        constrained, curriculum, explainer, timeout_seconds, material, changes.reason, tools, guard
    )
    version = current.version + 1
    revised = replace(
        explained,
        activities=tuple(sorted(frozen + explained.activities, key=lambda a: a.sequence)),
        version=version,
        latest_version=version,
        created_at=now,
        reason=changes.reason,
        what_changed=None,
    )
    with tracer.start_as_current_span("plan.diff") as span:
        what_changed = _diff(current, revised, tuple(a.topic_id for a in frozen))
        span.set_attribute("plan.changed_constraints", [c.field for c in what_changed.constraints])
        span.set_attribute("plan.changed_topics", len(what_changed.topics))
    return replace(revised, what_changed=what_changed)
