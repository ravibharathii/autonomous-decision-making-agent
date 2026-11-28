"""The next-best-activity decision (Slice 4b, README Chapter 5).

The agent proposes one activity; deterministic rules decide whether it is allowed. When the
proposal breaks a rule, or the agent fails, the first eligible topic in plan order is returned,
labelled as a fallback with a reason.
"""

import contextvars
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from typing import Annotated, Any, Protocol

from opentelemetry import trace
from pydantic import BaseModel, Field

from study_planner_api.domain import Curriculum, StudyPlan
from study_planner_api.explainer import (
    ExplainerOutputError,
    ExplainerOutputLimitError,
    ExplainerTurnLimitError,
)
from study_planner_api.planner import topics_of

PROMPT_VERSION = "next_activity_v1"

# Loop limits, fixed in code like Slice 3c's: they cap cost and behaviour.
MAX_CHOOSER_TURNS = 3  # model calls, including the final structured answer
MAX_PROGRESS_READS = 2  # calls of the get_plan_progress tool
MAX_REASON_LENGTH = 300

logger = logging.getLogger("study_planner_api")
tracer = trace.get_tracer("study_planner_api")


class ActivityChoice(BaseModel):
    """Structured agent output: the one activity to study next."""

    topic_id: Annotated[str, Field(min_length=1, max_length=100)]
    reason: Annotated[str, Field(min_length=1, max_length=MAX_REASON_LENGTH)]
    minutes: Annotated[int, Field(ge=1)]


@dataclass(frozen=True)
class TopicState:
    """One topic of a plan as the decision sees it."""

    topic_id: str
    title: str
    status: str
    prerequisites: tuple[str, ...]
    suggested_minutes: int | None


@dataclass(frozen=True)
class ChoiceRequest:
    """Everything the agent may see besides the tool. Goal and memories are untrusted data."""

    subject_name: str
    goal: str
    weekly_minutes: int
    memories: tuple[str, ...]


@dataclass(frozen=True)
class ChooserResult:
    """A schema-valid choice and the provider-reported usage."""

    choice: ActivityChoice
    input_tokens: int | None
    output_tokens: int | None
    model_turns: int | None = None


@dataclass(frozen=True)
class Suggestion:
    """The answer to "what should I study next?"."""

    plan_complete: bool
    topic_id: str | None
    title: str | None
    reason: str | None
    minutes: int | None
    source: str  # agent | fallback | rules (nothing left to choose)
    fallback_reason: str | None
    memory_records_used: int
    provider: str
    model_id: str
    prompt_version: str
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    model_turns: int | None = None


def topic_title(topic_id: str) -> str:
    """The display name the page uses for a topic."""
    return " ".join(word.capitalize() for word in topic_id.split("-"))


def topic_states(plan: StudyPlan, curriculum: Curriculum) -> tuple[TopicState, ...]:
    """The plan's topics in order, with status and prerequisites, from the plan's own snapshot
    (Slice 5d), so a later curriculum change never changes the rules for an existing plan."""
    topics = {topic.topic_id: topic for topic in topics_of(plan, curriculum)}
    in_plan = {activity.topic_id for activity in plan.activities}
    statuses = {progress.topic_id: progress.status for progress in plan.progress}
    return tuple(
        TopicState(
            topic_id=activity.topic_id,
            title=topics[activity.topic_id].title,
            status=statuses.get(activity.topic_id, "not_started"),
            prerequisites=tuple(
                required
                for required in topics[activity.topic_id].prerequisites
                if required in in_plan
            ),
            suggested_minutes=activity.suggested_minutes,
        )
        for activity in plan.activities
    )


def eligible_topics(states: tuple[TopicState, ...]) -> list[TopicState]:
    """Topics not done whose prerequisites are all done, in plan order."""
    done = {state.topic_id for state in states if state.status == "done"}
    return [
        state
        for state in states
        if state.status != "done" and all(required in done for required in state.prerequisites)
    ]


class ProgressReader:
    """The agent's only tool: one plan's progress, fixed by the server (plan and owner)."""

    def __init__(self, states: tuple[TopicState, ...]) -> None:
        self._states = states
        self.reads = 0

    @property
    def states(self) -> tuple[TopicState, ...]:
        return self._states

    def __call__(self) -> list[dict[str, Any]]:
        self.reads += 1
        with tracer.start_as_current_span("progress.read") as span:
            span.set_attribute("progress.topics", len(self._states))
            span.set_attribute(
                "progress.done", sum(state.status == "done" for state in self._states)
            )
            return [
                {
                    "topic_id": state.topic_id,
                    "title": state.title,
                    "status": state.status,
                    "prerequisites": list(state.prerequisites),
                    "suggested_minutes": state.suggested_minutes,
                }
                for state in self._states
            ]


class ActivityChooser(Protocol):
    """Port implemented by model-backed and fake choosers."""

    provider: str
    model_id: str

    def choose(
        self, request: ChoiceRequest, cancel: threading.Event, progress: ProgressReader
    ) -> ChooserResult:
        """Return one schema-valid choice, reading progress only through the tool."""
        ...


def _allowed(choice: ActivityChoice, eligible: list[TopicState], weekly_minutes: int) -> bool:
    return choice.topic_id in {state.topic_id for state in eligible} and (
        choice.minutes <= weekly_minutes
    )


def _ask(
    chooser: ActivityChooser,
    request: ChoiceRequest,
    progress: ProgressReader,
    timeout_seconds: float,
) -> tuple[ChooserResult | None, str | None]:
    cancel = threading.Event()
    executor = ThreadPoolExecutor(max_workers=1)

    def call() -> ChooserResult:
        with tracer.start_as_current_span("chooser.call"):
            return chooser.choose(request, cancel, progress)

    try:
        # copy_context() keeps the model call's spans in this request's trace.
        context = contextvars.copy_context()
        return executor.submit(context.run, call).result(timeout_seconds), None
    except FutureTimeoutError:
        cancel.set()
        return None, "timeout"
    except ExplainerTurnLimitError:
        return None, "turn_limit"
    except (ExplainerOutputError, ExplainerOutputLimitError):
        return None, "no_choice"
    except Exception as error:
        logger.warning("chooser_error error_type=%s", type(error).__name__)
        return None, "model_error"
    finally:
        executor.shutdown(wait=False)


def suggest_next_activity(
    plan: StudyPlan,
    curriculum: Curriculum,
    chooser: ActivityChooser,
    memories: tuple[str, ...],
    timeout_seconds: float,
) -> Suggestion:
    """Ask the agent for one next activity and accept it only if the rules allow it."""
    started = time.perf_counter()
    states = topic_states(plan, curriculum)
    eligible = eligible_topics(states)

    def suggestion(
        state: TopicState | None,
        reason: str | None,
        minutes: int | None,
        source: str,
        fallback_reason: str | None = None,
        result: ChooserResult | None = None,
    ) -> Suggestion:
        return Suggestion(
            plan_complete=state is None,
            topic_id=state.topic_id if state else None,
            title=state.title if state else None,
            reason=reason,
            minutes=minutes,
            source=source,
            fallback_reason=fallback_reason,
            memory_records_used=len(memories),
            provider=chooser.provider,
            model_id=chooser.model_id,
            prompt_version=PROMPT_VERSION,
            latency_ms=round((time.perf_counter() - started) * 1000),
            input_tokens=result.input_tokens if result else None,
            output_tokens=result.output_tokens if result else None,
            model_turns=result.model_turns if result else None,
        )

    if not eligible:
        return suggestion(None, None, None, "rules")

    request = ChoiceRequest(curriculum.display_name, plan.goal, plan.weekly_minutes, memories)
    result, failure = _ask(chooser, request, ProgressReader(states), timeout_seconds)
    with tracer.start_as_current_span("next_activity.rule_check") as span:
        if result is not None:
            span.set_attribute("next_activity.proposed_topic_id", result.choice.topic_id)
            span.set_attribute("next_activity.proposed_minutes", result.choice.minutes)
            if _allowed(result.choice, eligible, plan.weekly_minutes):
                chosen = next(s for s in eligible if s.topic_id == result.choice.topic_id)
                answer = suggestion(
                    chosen, result.choice.reason, result.choice.minutes, "agent", result=result
                )
            else:
                failure = "rule_violation"
        if failure is not None:
            first = eligible[0]
            answer = suggestion(
                first,
                f"{first.title} is next in your plan and its prerequisites are done.",
                min(plan.weekly_minutes, first.suggested_minutes or plan.weekly_minutes),
                "fallback",
                failure,
                result,
            )
        span.set_attribute("next_activity.source", answer.source)
        span.set_attribute("next_activity.topic_id", str(answer.topic_id))
        if answer.fallback_reason:
            span.set_attribute("next_activity.fallback_reason", answer.fallback_reason)
    return answer
