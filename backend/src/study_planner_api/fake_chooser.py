"""Deterministic next-activity chooser for tests and cost-free local runs."""

import threading

from study_planner_api.next_activity import (
    ActivityChoice,
    ChoiceRequest,
    ChooserResult,
    ProgressReader,
)

FAILURE_MARKER = "#fail-agent"
RULE_BREAK_MARKER = "#break-rules"


class FakeActivityChooser:
    """Reads progress once and picks the first topic whose prerequisites are done (or, with
    RULE_BREAK_MARKER in the goal, the last topic, to show the rule check at work)."""

    provider = "fake"
    model_id = "fake-chooser-v1"

    def choose(
        self, request: ChoiceRequest, cancel: threading.Event, progress: ProgressReader
    ) -> ChooserResult:
        if FAILURE_MARKER in request.goal:
            raise RuntimeError("simulated model failure")
        topics = progress()
        done = {topic["topic_id"] for topic in topics if topic["status"] == "done"}
        candidates = [
            topic
            for topic in topics
            if topic["status"] != "done" and set(topic["prerequisites"]) <= done
        ]
        pick = topics[-1] if RULE_BREAK_MARKER in request.goal else candidates[0]
        reason = f"{pick['title']} is your next step: its prerequisites are done."
        if request.memories:
            reason += f" I remember: {request.memories[0]}"[: 300 - len(reason)]
        minutes = min(request.weekly_minutes, pick["suggested_minutes"] or request.weekly_minutes)
        return ChooserResult(
            ActivityChoice(topic_id=pick["topic_id"], reason=reason, minutes=minutes), 0, 0
        )
