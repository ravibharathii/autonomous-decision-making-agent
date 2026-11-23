"""Deterministic explainer for tests and cost-free local runs. Never used for real learners."""

import threading

from study_planner_api.explainer import (
    ActivityExplanation,
    CourseSearch,
    ExplainerResult,
    ExplanationRequest,
    PlanExplanation,
    UpdatesLookup,
)

FAILURE_MARKER = "#fail-agent"


class FakePlanExplainer:
    """Searches once with the goal, cites the top result on every topic, attaches the top recent
    AWS update (if any) to the first topic, weights topics equally and explains each by its
    position in the sequence."""

    provider = "fake"
    model_id = "fake-explainer-v1"

    def explain(
        self,
        request: ExplanationRequest,
        cancel: threading.Event,
        search: CourseSearch | None,
        updates: UpdatesLookup | None = None,
    ) -> ExplainerResult:
        if FAILURE_MARKER in request.goal:
            raise RuntimeError("simulated model failure")
        found = search(request.goal) if search is not None else []
        citations = [found[0].chunk_id] if found else []
        recent = updates(request.goal) if updates is not None else []
        first_update = [recent[0]["update_id"]] if recent else []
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
                updates=first_update if index == 1 else [],
            )
            for index, topic_id in enumerate(request.topic_ids, start=1)
        ]
        return ExplainerResult(PlanExplanation(activities=activities), 0, 0)
