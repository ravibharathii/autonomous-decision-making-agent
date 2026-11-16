"""Agent explanation port, deterministic output validation, and labelled baseline fallback."""

import contextvars
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass, replace
from typing import Annotated, Protocol

from opentelemetry import trace
from pydantic import BaseModel, Field

from study_planner_api.domain import (
    Curriculum,
    GenerationMetadata,
    PlanActivity,
    StudyPlan,
)

PROMPT_VERSION = "plan_explainer_v2"

logger = logging.getLogger("study_planner_api")
tracer = trace.get_tracer("study_planner_api")


class ActivityExplanation(BaseModel):
    """Structured agent output for one planned topic."""

    topic_id: str
    explanation: Annotated[str, Field(min_length=1, max_length=600)]
    weight: Annotated[int, Field(ge=1, le=10)]


class PlanExplanation(BaseModel):
    """Structured agent output for a whole plan."""

    activities: list[ActivityExplanation]


class ExplainerOutputError(ValueError):
    """Raised by an explainer when the model output does not match the schema."""


class ExplainerOutputLimitError(ValueError):
    """Raised by an explainer when the model stopped at its output-token limit."""


@dataclass(frozen=True)
class ExplanationRequest:
    """Everything the agent may see. The goal is untrusted learner data."""

    subject_name: str
    goal: str
    topic_ids: tuple[str, ...]
    weekly_minutes: int
    target_weeks: int


@dataclass(frozen=True)
class ExplainerResult:
    """Validated-schema output and the provider-reported token usage."""

    explanation: PlanExplanation
    input_tokens: int | None
    output_tokens: int | None


class PlanExplainer(Protocol):
    """Port implemented by model-backed and fake explainers."""

    provider: str
    model_id: str

    def explain(self, request: ExplanationRequest, cancel: threading.Event) -> ExplainerResult:
        """Return structured explanations, stopping early when cancel is set."""
        ...


def allocate_minutes(weights: tuple[int, ...], budget: int) -> list[int]:
    """Turn relative weights into whole minutes that always sum exactly to the budget.

    Every topic gets one minute; the rest is shared in proportion to the weights using the
    largest-remainder method (ties go to the earlier topic). Integer arithmetic only.
    The caller guarantees budget >= len(weights).
    """
    remaining = budget - len(weights)
    total_weight = sum(weights)
    shares = [divmod(remaining * weight, total_weight) for weight in weights]
    minutes = [1 + whole for whole, _ in shares]
    leftover = remaining - sum(whole for whole, _ in shares)
    by_remainder = sorted(range(len(weights)), key=lambda index: (-shares[index][1], index))
    for index in by_remainder[:leftover]:
        minutes[index] += 1
    return minutes


def _rejection(plan: StudyPlan, output: PlanExplanation) -> str | None:
    expected = [activity.topic_id for activity in plan.activities]
    if [item.topic_id for item in output.activities] != expected:
        return "topics_mismatch"
    return None


def _traced_call(
    explainer: PlanExplainer, request: ExplanationRequest, cancel: threading.Event
) -> ExplainerResult:
    with tracer.start_as_current_span("explainer.call"):
        return explainer.explain(request, cancel)


def explain_plan(
    plan: StudyPlan,
    curriculum: Curriculum,
    explainer: PlanExplainer,
    timeout_seconds: float,
) -> StudyPlan:
    """Return an agent-explained plan, or the baseline plan labelled with a fallback reason."""
    attributes = {
        "gen_ai.provider.name": explainer.provider,
        "gen_ai.request.model": explainer.model_id,
        "prompt.version": PROMPT_VERSION,
    }
    with tracer.start_as_current_span("plan.explain", attributes=attributes):
        explained = _explain(plan, curriculum, explainer, timeout_seconds)
        with tracer.start_as_current_span("plan.validate") as span:
            assert explained.generation is not None
            span.set_attribute("plan.source", explained.generation.source)
            if explained.generation.fallback_reason:
                span.set_attribute("plan.fallback_reason", explained.generation.fallback_reason)
        return explained


def _explain(
    plan: StudyPlan,
    curriculum: Curriculum,
    explainer: PlanExplainer,
    timeout_seconds: float,
) -> StudyPlan:
    request = ExplanationRequest(
        subject_name=curriculum.display_name,
        goal=plan.goal,
        topic_ids=tuple(activity.topic_id for activity in plan.activities),
        weekly_minutes=plan.weekly_minutes,
        target_weeks=plan.target_weeks,
    )
    budget = plan.weekly_minutes * plan.target_weeks
    cancel = threading.Event()
    started = time.perf_counter()
    result: ExplainerResult | None = None
    error_type: str | None = None
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        if budget < len(plan.activities):
            reason: str | None = "budget_too_small"
        else:
            # copy_context() carries the current trace into the worker thread, so the model
            # call's spans join this request's trace instead of starting a new one.
            context = contextvars.copy_context()
            result = executor.submit(
                context.run, _traced_call, explainer, request, cancel
            ).result(timeout_seconds)
            reason = _rejection(plan, result.explanation)
    except FutureTimeoutError:
        cancel.set()
        reason = "timeout"
    except ExplainerOutputError:
        reason = "schema_invalid"
    except ExplainerOutputLimitError:
        reason = "output_limit"
    except Exception as error:
        reason = "model_error"
        error_type = type(error).__name__
    finally:
        executor.shutdown(wait=False)
    if reason is not None:
        logger.warning(
            "explainer_fallback correlation_id=%s provider=%s model_id=%s reason=%s error_type=%s",
            plan.correlation_id,
            explainer.provider,
            explainer.model_id,
            reason,
            error_type,
        )

    def metadata(source: str) -> GenerationMetadata:
        return GenerationMetadata(
            source=source,
            provider=explainer.provider,
            model_id=explainer.model_id,
            prompt_version=PROMPT_VERSION,
            latency_ms=round((time.perf_counter() - started) * 1000),
            input_tokens=result.input_tokens if result else None,
            output_tokens=result.output_tokens if result else None,
            fallback_reason=reason,
        )

    if reason is not None or result is None:
        return replace(plan, generation=metadata("baseline"))
    minutes = allocate_minutes(tuple(item.weight for item in result.explanation.activities), budget)
    activities = tuple(
        PlanActivity(
            sequence=activity.sequence,
            topic_id=activity.topic_id,
            explanation=item.explanation,
            suggested_minutes=allocated,
        )
        for activity, item, allocated in zip(
            plan.activities, result.explanation.activities, minutes, strict=True
        )
    )
    return replace(plan, activities=activities, generation=metadata("agent"))
