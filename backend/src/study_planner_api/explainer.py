"""Agent explanation port, deterministic output validation, and labelled baseline fallback."""

import contextvars
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass, replace
from typing import Annotated, Any, Protocol

from opentelemetry import trace
from pydantic import BaseModel, Field

from study_planner_api.course_material import CourseMaterialError, RetrievedChunk
from study_planner_api.domain import (
    AwsUpdate,
    Citation,
    Curriculum,
    GenerationMetadata,
    PlanActivity,
    StudyPlan,
)
from study_planner_api.guardrail import OFF, Guard, Verdict

PROMPT_VERSION = "plan_explainer_v5"
# Slice 5e: generated subjects have no approved material, so the explainer has no tools.
GENERATED_PROMPT_VERSION = "plan_explainer_generated_v1"

# Loop limits (Slice 3c). Fixed in code: they cap cost and behaviour, so changing them is a
# reviewed, tested change recorded with the prompt version.
MAX_MODEL_TURNS = 4  # model calls per plan, including the final structured answer
MAX_SEARCHES = 3  # further searches are cancelled and the model is told to answer
SEARCH_RESULT_LIMIT = 5  # passages per search, set by the server, never by the model
MAX_CITATIONS_PER_TOPIC = 3
MAX_UPDATE_LOOKUPS = 1  # recent_aws_updates calls per plan (Slice 5a)
MAX_UPDATES_PER_TOPIC = 2

logger = logging.getLogger("study_planner_api")
tracer = trace.get_tracer("study_planner_api")


class ActivityExplanation(BaseModel):
    """Structured agent output for one planned topic."""

    topic_id: str
    explanation: Annotated[str, Field(min_length=1, max_length=600)]
    weight: Annotated[int, Field(ge=1, le=10)]
    citations: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=200)]],
        Field(max_length=MAX_CITATIONS_PER_TOPIC),
    ] = Field(default_factory=list)
    updates: Annotated[
        list[Annotated[str, Field(min_length=1, max_length=40)]],
        Field(max_length=MAX_UPDATES_PER_TOPIC),
    ] = Field(default_factory=list)


class PlanExplanation(BaseModel):
    """Structured agent output for a whole plan."""

    activities: list[ActivityExplanation]


class ExplainerOutputError(ValueError):
    """Raised by an explainer when the model output does not match the schema."""


class ExplainerOutputLimitError(ValueError):
    """Raised by an explainer when the model stopped at its output-token limit."""


class ExplainerTurnLimitError(RuntimeError):
    """Raised by an explainer when the agent loop needed more than MAX_MODEL_TURNS."""


class RetrievalError(RuntimeError):
    """The course material search failed (for example the Knowledge Base was unreachable)."""


class Searcher(Protocol):
    """The course material search port (CourseMaterialService.search)."""

    def search(self, subject_id: str, query: str, limit: int) -> list[RetrievedChunk]:
        """Return the best-matching chunks of one subject's material, best first."""
        ...


class CourseSearch:
    """One plan's view of the course material: the subject and result limit are fixed here,
    so the model only ever chooses the query text. Records every chunk it returned so that
    citations can be checked against what the agent actually saw.
    """

    def __init__(self, material: Searcher, subject_id: str) -> None:
        self._material = material
        self._subject_id = subject_id
        self.searches = 0
        self.failed = False
        self.retrieved: dict[str, RetrievedChunk] = {}

    @property
    def subject_id(self) -> str:
        return self._subject_id

    def absorb(self, chunks: list[RetrievedChunk]) -> None:
        """Passages retrieved elsewhere (Slice 7: in AgentCore Runtime), recorded as if searched
        here; a material that keeps passages (the evaluation's recorder) is told too."""
        for item in chunks:
            self.retrieved[item.chunk_id] = item
        remember = getattr(self._material, "remember", None)
        if remember is not None:
            remember(chunks)

    def __call__(self, query: str) -> list[RetrievedChunk]:
        self.searches += 1
        with tracer.start_as_current_span("retrieval.search") as span:
            span.set_attribute("retrieval.query", query)
            span.set_attribute("retrieval.subject_id", self._subject_id)
            span.set_attribute("retrieval.limit", SEARCH_RESULT_LIMIT)
            try:
                chunks = self._material.search(self._subject_id, query, SEARCH_RESULT_LIMIT)
            except CourseMaterialError:
                raise  # An unusable query: the model is told why and may try again.
            except Exception as error:
                self.failed = True
                raise RetrievalError("The course material search failed") from error
            span.set_attribute("retrieval.chunk_ids", [item.chunk_id for item in chunks])
            span.set_attribute("retrieval.scores", [item.score for item in chunks])
        for item in chunks:
            self.retrieved[item.chunk_id] = item
        return chunks


class ToolGateway(Protocol):
    """The read-only tools port (Slice 5a): AgentCore Gateway in the cloud, in-process locally."""

    def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Run one allow-listed tool; the result has "results" or "error"."""
        ...


class UpdatesLookup:
    """One plan's view of recent AWS announcements: records every update it returned so the
    agent can only attach those. A failure is told to the model; it is not a fallback."""

    def __init__(self, tools: ToolGateway) -> None:
        self._tools = tools
        self.lookups = 0
        self.failed = False
        self.returned: dict[str, AwsUpdate] = {}

    def __call__(self, query: str) -> list[dict[str, Any]]:
        self.lookups += 1
        with tracer.start_as_current_span("updates.lookup") as span:
            span.set_attribute("updates.query.content", query)
            try:
                response = self._tools.call("aws_whats_new", {"query": query})
            except Exception:
                response = {"error": "unavailable"}
            if "error" in response:
                self.failed = True
                span.set_attribute("updates.status", "unavailable")
                return []
            found: list[dict[str, Any]] = list(response["results"])
            span.set_attribute("updates.ids", [item["update_id"] for item in found])
        for item in found:
            self.returned[item["update_id"]] = AwsUpdate(
                item["update_id"], item["title"], item["url"], item["published"]
            )
        return found


@dataclass(frozen=True)
class ExplanationRequest:
    """Everything the agent may see. The goal is untrusted learner data."""

    subject_name: str
    goal: str
    topic_ids: tuple[str, ...]
    weekly_minutes: int
    target_weeks: int
    revision_reason: str | None = None  # Slice 4c: why the learner revised; untrusted
    topic_titles: tuple[str, ...] = ()  # Slice 5e: generated topics, whose IDs need titles


@dataclass(frozen=True)
class ExplainerResult:
    """Validated-schema output and the provider-reported token usage."""

    explanation: PlanExplanation
    input_tokens: int | None
    output_tokens: int | None
    model_turns: int | None = None


class PlanExplainer(Protocol):
    """Port implemented by model-backed and fake explainers."""

    provider: str
    model_id: str

    def explain(
        self,
        request: ExplanationRequest,
        cancel: threading.Event,
        search: CourseSearch | None,
        updates: UpdatesLookup | None = None,
    ) -> ExplainerResult:
        """Return structured explanations, searching only through search (None: no tools),
        stopping on cancel."""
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


def _rejection(
    plan: StudyPlan,
    output: PlanExplanation,
    search: CourseSearch | None,
    updates: UpdatesLookup | None,
) -> str | None:
    expected = [activity.topic_id for activity in plan.activities]
    if [item.topic_id for item in output.activities] != expected:
        return "topics_mismatch"
    # Citations are checked, not trusted: each must be a chunk the tool returned in this run.
    retrieved = search.retrieved if search else {}
    if any(cited not in retrieved for item in output.activities for cited in item.citations):
        return "citation_invalid"
    returned = updates.returned if updates else {}
    if any(update not in returned for item in output.activities for update in item.updates):
        return "update_invalid"
    return None


def _citations(chunk_ids: list[str], search: CourseSearch | None) -> tuple[Citation, ...]:
    if search is None:
        return ()  # a generated plan: any citation was already rejected
    unique = dict.fromkeys(chunk_ids)
    return tuple(
        Citation(
            chunk_id=chunk_id,
            source_id=search.retrieved[chunk_id].source_id,
            title=search.retrieved[chunk_id].title,
            official_url=search.retrieved[chunk_id].official_url,
            version=search.retrieved[chunk_id].version,
        )
        for chunk_id in unique
    )


def _traced_call(
    explainer: PlanExplainer,
    request: ExplanationRequest,
    cancel: threading.Event,
    search: CourseSearch | None,
    updates: UpdatesLookup | None,
) -> ExplainerResult:
    with tracer.start_as_current_span("explainer.call"):
        if updates is None:
            return explainer.explain(request, cancel, search)
        return explainer.explain(request, cancel, search, updates)


def explain_plan(
    plan: StudyPlan,
    curriculum: Curriculum,
    explainer: PlanExplainer,
    timeout_seconds: float,
    material: Searcher | None,
    revision_reason: str | None = None,
    tools: ToolGateway | None = None,
    guard: Guard = OFF,
) -> StudyPlan:
    """Return an agent-explained plan, or the baseline plan labelled with a fallback reason.

    With no material (Slice 5e, a generated subject) the explainer has no tools at all. Each
    explanation is checked by the guardrail before it is kept (Slice 6b)."""
    attributes = {
        "gen_ai.provider.name": explainer.provider,
        "gen_ai.request.model": explainer.model_id,
        "prompt.version": PROMPT_VERSION if material is not None else GENERATED_PROMPT_VERSION,
    }
    with tracer.start_as_current_span("plan.explain", attributes=attributes):
        explained = _explain(
            plan, curriculum, explainer, timeout_seconds, material, revision_reason, tools, guard
        )
        with tracer.start_as_current_span("plan.validate") as span:
            generation = explained.generation
            assert generation is not None
            span.set_attribute("plan.source", generation.source)
            if generation.fallback_reason:
                span.set_attribute("plan.fallback_reason", generation.fallback_reason)
            span.set_attribute("agent.searches", generation.searches or 0)
            if generation.model_turns is not None:
                span.set_attribute("agent.model_turns", generation.model_turns)
            cited = dict.fromkeys(
                citation.chunk_id
                for activity in explained.activities
                for citation in activity.citations
            )
            span.set_attribute("plan.cited_chunk_ids", list(cited))
            attached = dict.fromkeys(
                update.update_id for activity in explained.activities for update in activity.updates
            )
            span.set_attribute("plan.update_ids", list(attached))
        return explained


def _explain(
    plan: StudyPlan,
    curriculum: Curriculum,
    explainer: PlanExplainer,
    timeout_seconds: float,
    material: Searcher | None,
    revision_reason: str | None,
    tools: ToolGateway | None,
    guard: Guard,
) -> StudyPlan:
    search = CourseSearch(material, plan.subject_id) if material is not None else None
    updates = UpdatesLookup(tools) if tools is not None and search is not None else None
    titles = {topic.topic_id: topic.label for topic in curriculum.topics}
    request = ExplanationRequest(
        subject_name=curriculum.display_name,
        goal=plan.goal,
        topic_ids=tuple(activity.topic_id for activity in plan.activities),
        weekly_minutes=plan.weekly_minutes,
        target_weeks=plan.target_weeks,
        revision_reason=revision_reason,
        topic_titles=(
            tuple(titles[activity.topic_id] for activity in plan.activities)
            if search is None
            else ()
        ),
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
                context.run, _traced_call, explainer, request, cancel, search, updates
            ).result(timeout_seconds)
            reason = _rejection(plan, result.explanation, search, updates)
    except FutureTimeoutError:
        cancel.set()
        reason = "timeout"
    except ExplainerOutputError:
        reason = "schema_invalid"
    except ExplainerOutputLimitError:
        reason = "output_limit"
    except ExplainerTurnLimitError:
        reason = "turn_limit"
    except Exception as error:
        reason = "model_error"
        error_type = type(error).__name__
    finally:
        executor.shutdown(wait=False)
    if search is not None and search.failed and reason != "timeout":
        # A failed search means the explanations may rest on missing material.
        reason = "retrieval_error"
        error_type = None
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
            prompt_version=PROMPT_VERSION if search is not None else GENERATED_PROMPT_VERSION,
            latency_ms=round((time.perf_counter() - started) * 1000),
            input_tokens=result.input_tokens if result else None,
            output_tokens=result.output_tokens if result else None,
            fallback_reason=reason,
            searches=search.searches if search is not None else 0,
            model_turns=result.model_turns if result else None,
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
            citations=_citations(item.citations, search),
            updates=tuple(updates.returned[update_id] for update_id in dict.fromkeys(item.updates))
            if updates
            else (),
        )
        for activity, item, allocated in zip(
            plan.activities, result.explanation.activities, minutes, strict=True
        )
    )
    verdicts = _guarded(activities, result.explanation.activities, search, plan.goal, guard)
    if any(verdict.blocked for verdict in verdicts):
        reason = "guardrail_blocked"
        logger.warning(
            "explainer_fallback correlation_id=%s provider=%s model_id=%s reason=%s",
            plan.correlation_id,
            explainer.provider,
            explainer.model_id,
            reason,
        )
        return replace(plan, generation=metadata("baseline"))
    if verdicts:
        activities = tuple(
            replace(activity, explanation=verdict.text)
            for activity, verdict in zip(activities, verdicts, strict=True)
        )
    return replace(plan, activities=activities, generation=metadata("agent"))


GUARD_WORKERS = 4


def _guarded(
    activities: tuple[PlanActivity, ...],
    items: list[ActivityExplanation],
    search: CourseSearch | None,
    goal: str,
    guard: Guard,
) -> list[Verdict]:
    """Each explanation through the output guardrail, a few at a time; grounding against its
    own cited passages and the goal, in shadow (Slice 6b, D4)."""
    if guard.mode == "off":
        return []

    def one(activity: PlanActivity, item: ActivityExplanation) -> Verdict:
        cited = dict.fromkeys(item.citations or []) if search is not None else {}
        passages = [search.retrieved[chunk_id].text for chunk_id in cited] if search else []
        source = "\n\n".join(passages) or None
        return guard.check(
            "plan.explanation",
            "OUTPUT",
            activity.explanation or "",
            grounding_source=source,
            query=goal if source else None,
        )

    contexts = [contextvars.copy_context() for _ in activities]  # spans join this trace
    with ThreadPoolExecutor(max_workers=GUARD_WORKERS) as pool:
        return list(pool.map(lambda c, a, i: c.run(one, a, i), contexts, activities, items))
