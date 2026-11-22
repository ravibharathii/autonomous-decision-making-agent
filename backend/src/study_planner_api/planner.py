"""Deterministic study-plan construction."""

from study_planner_api.domain import (
    Curriculum,
    CurriculumError,
    PlanActivity,
    PlanRequest,
    PlanTopic,
    StudyPlan,
)

WHOLE_SUBJECT = "whole_subject"


def _ordered_topic_ids(curriculum: Curriculum) -> list[str]:
    topic_ids = [topic.topic_id for topic in curriculum.topics]
    if len(topic_ids) != len(set(topic_ids)):
        raise CurriculumError("curriculum contains a duplicate topic")

    known = set(topic_ids)
    prerequisites = {topic.topic_id: set(topic.prerequisites) for topic in curriculum.topics}
    if any(required not in known for values in prerequisites.values() for required in values):
        raise CurriculumError("curriculum contains a missing prerequisite")

    ordered: list[str] = []
    while prerequisites:
        ready = [
            topic.topic_id
            for topic in curriculum.topics
            if topic.topic_id in prerequisites and not prerequisites[topic.topic_id]
        ]
        if not ready:
            raise CurriculumError("curriculum contains a dependency cycle")
        for topic_id in ready:
            ordered.append(topic_id)
            prerequisites.pop(topic_id)
            for remaining in prerequisites.values():
                remaining.discard(topic_id)
    return ordered


def path_topic_ids(curriculum: Curriculum, focus_topic_id: str) -> list[str]:
    """The focus topic and all its prerequisites, transitively, in curriculum order (Slice 5d).

    The model only names the focus; code decides the path, so no prerequisite is ever dropped.
    """
    ordered = _ordered_topic_ids(curriculum)
    if focus_topic_id == WHOLE_SUBJECT:
        return ordered
    prerequisites = {topic.topic_id: topic.prerequisites for topic in curriculum.topics}
    if focus_topic_id not in prerequisites:
        raise CurriculumError(f"unknown focus topic '{focus_topic_id}'")
    needed: set[str] = set()
    pending = [focus_topic_id]
    while pending:
        topic_id = pending.pop()
        if topic_id not in needed:
            needed.add(topic_id)
            pending.extend(prerequisites[topic_id])
    return [topic_id for topic_id in ordered if topic_id in needed]


def plan_topics(curriculum: Curriculum, topic_ids: list[str]) -> tuple[PlanTopic, ...]:
    """The snapshot a version stores: each topic's title and its prerequisites on this path."""
    by_id = {topic.topic_id: topic for topic in curriculum.topics}
    on_path = set(topic_ids)
    return tuple(
        PlanTopic(
            topic_id,
            by_id[topic_id].label,
            tuple(required for required in by_id[topic_id].prerequisites if required in on_path),
        )
        for topic_id in topic_ids
    )


def create_plan(
    request: PlanRequest,
    curriculum: Curriculum,
    plan_id: str,
    correlation_id: str,
    focus_topic_id: str = WHOLE_SUBJECT,
) -> StudyPlan:
    """Create plan version one: the path to the focus topic (the whole subject by default)."""
    topic_ids = path_topic_ids(curriculum, focus_topic_id)
    activities = tuple(
        PlanActivity(sequence=index, topic_id=topic_id)
        for index, topic_id in enumerate(topic_ids, start=1)
    )
    return StudyPlan(
        plan_id=plan_id,
        correlation_id=correlation_id,
        version=1,
        status="active",
        subject_id=request.subject_id,
        goal=request.goal,
        weekly_minutes=request.weekly_minutes,
        target_weeks=request.target_weeks,
        activities=activities,
        topics=plan_topics(curriculum, topic_ids),
    )


def topics_of(plan: StudyPlan, curriculum: Curriculum) -> tuple[PlanTopic, ...]:
    """The plan version's own topics; plans from before Slice 5d derive them from the curriculum."""
    return plan.topics or plan_topics(curriculum, [a.topic_id for a in plan.activities])
