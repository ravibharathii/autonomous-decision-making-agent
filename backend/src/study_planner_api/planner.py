"""Deterministic study-plan construction."""

from study_planner_api.domain import (
    Curriculum,
    CurriculumError,
    PlanActivity,
    PlanRequest,
    StudyPlan,
)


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


def create_plan(
    request: PlanRequest,
    curriculum: Curriculum,
    plan_id: str,
    correlation_id: str,
) -> StudyPlan:
    """Create plan version one from a valid request and curriculum."""
    activities = tuple(
        PlanActivity(sequence=index, topic_id=topic_id)
        for index, topic_id in enumerate(_ordered_topic_ids(curriculum), start=1)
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
    )

