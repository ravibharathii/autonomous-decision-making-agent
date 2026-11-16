"""Deterministic explainer for tests and cost-free local runs. Never used for real learners."""

import threading

from study_planner_api.explainer import (
    ActivityExplanation,
    ExplainerResult,
    ExplanationRequest,
    PlanExplanation,
)

FAILURE_MARKER = "#fail-agent"


class FakePlanExplainer:
    """Weights every topic equally and explains each topic by its position in the sequence."""

    provider = "fake"
    model_id = "fake-explainer-v1"

    def explain(self, request: ExplanationRequest, cancel: threading.Event) -> ExplainerResult:
        if FAILURE_MARKER in request.goal:
            raise RuntimeError("simulated model failure")
        count = len(request.topic_ids)
        activities = [
            ActivityExplanation(
                topic_id=topic_id,
                explanation=(
                    f"Step {index} of {count} in {request.subject_name}: "
                    "builds on the earlier steps toward your goal."
                ),
                weight=1,
            )
            for index, topic_id in enumerate(request.topic_ids, start=1)
        ]
        return ExplainerResult(PlanExplanation(activities=activities), 0, 0)
