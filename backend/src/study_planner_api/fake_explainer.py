"""Deterministic explainer for tests and cost-free local runs. Never used for real learners."""

import threading

from study_planner_api.explainer import (
    ActivityExplanation,
    CourseSearch,
    ExplainerResult,
    ExplanationRequest,
    PlanExplanation,
)

FAILURE_MARKER = "#fail-agent"


class FakePlanExplainer:
    """Searches once with the goal, cites the top result on every topic, weights topics equally
    and explains each by its position in the sequence."""

    provider = "fake"
    model_id = "fake-explainer-v1"

    def explain(
        self, request: ExplanationRequest, cancel: threading.Event, search: CourseSearch
    ) -> ExplainerResult:
        if FAILURE_MARKER in request.goal:
            raise RuntimeError("simulated model failure")
        found = search(request.goal)
        citations = [found[0].chunk_id] if found else []
        count = len(request.topic_ids)
        activities = [
            ActivityExplanation(
                topic_id=topic_id,
                explanation=(
                    f"Step {index} of {count} in {request.subject_name}: "
                    "builds on the earlier steps toward your goal."
                ),
                weight=1,
                citations=citations,
            )
            for index, topic_id in enumerate(request.topic_ids, start=1)
        ]
        return ExplainerResult(PlanExplanation(activities=activities), 0, 0)
