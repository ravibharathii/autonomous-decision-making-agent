"""Application entry point and HTTP contracts for the Study Planner API."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime
from typing import Annotated, Any, Literal, cast
from uuid import UUID, uuid4

from fastapi import FastAPI, Header, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.trace import TracerProvider
from pydantic import BaseModel, Field

from study_planner_api.admin_api import (
    AdminConfigurationError,
    admin_router,
    admin_token_from,
    checked_admin_token,
)
from study_planner_api.course_material import CourseMaterialService
from study_planner_api.course_material_backend import course_material_factory
from study_planner_api.curricula import CurriculumNotFoundError, get_curriculum, list_curricula
from study_planner_api.domain import PlanPage, PlanRequest, StudyPlan, TopicProgress
from study_planner_api.dynamodb_repository import repository_factory, table_factory
from study_planner_api.explainer import PlanExplainer, explain_plan
from study_planner_api.learner_memory import (
    NOTE_MAX_LENGTH,
    LearnerMemory,
    MemoryEvent,
    forget,
    learner_memory_factory,
    recall,
    remember,
)
from study_planner_api.logging_config import configure_logging
from study_planner_api.next_activity import (
    ActivityChooser,
    Suggestion,
    suggest_next_activity,
    topic_title,
)
from study_planner_api.planner import create_plan
from study_planner_api.providers import build_chooser, build_explainer, planner_timeout_seconds
from study_planner_api.repository import (
    InvalidCursorError,
    PlanAlreadyExistsError,
    PlanNotFoundError,
    PlanRepository,
)
from study_planner_api.telemetry import build_tracer_provider, install_telemetry

logger = logging.getLogger("study_planner_api")
tracer = trace.get_tracer("study_planner_api")

_FROM_ENVIRONMENT: Any = object()

__all__ = ["AdminConfigurationError", "create_app"]


class CreatePlanRequest(BaseModel):
    """Public request contract for creating a study plan."""

    subject_id: Annotated[str, Field(min_length=1)]
    goal: Annotated[str, Field(min_length=1, max_length=500)]
    weekly_minutes: Annotated[int, Field(gt=0)]
    target_weeks: Annotated[int, Field(gt=0)]


class SubjectResponse(BaseModel):
    """Public representation of a configured subject."""

    subject_id: str
    display_name: str


class CitationResponse(BaseModel):
    """A course material passage the agent cited for an activity."""

    chunk_id: str
    source_id: str
    title: str
    official_url: str
    version: str


class ActivityResponse(BaseModel):
    """Public representation of an ordered study activity."""

    sequence: int
    topic_id: str
    explanation: str | None
    suggested_minutes: int | None
    citations: list[CitationResponse]
    progress_status: str


class GenerationResponse(BaseModel):
    """How the plan was produced, for transparency and comparison with the baseline."""

    source: str
    provider: str
    model_id: str
    prompt_version: str
    latency_ms: int
    input_tokens: int | None
    output_tokens: int | None
    fallback_reason: str | None
    searches: int | None
    model_turns: int | None


class PlanResponse(BaseModel):
    """Public representation of a persisted plan."""

    plan_id: str
    correlation_id: str
    version: int
    status: str
    subject_id: str
    goal: str
    weekly_minutes: int
    target_weeks: int
    activities: list[ActivityResponse]
    generation: GenerationResponse | None
    created_at: str | None


class PlanSummaryResponse(BaseModel):
    """One entry in a learner's plan list."""

    plan_id: str
    subject_id: str
    goal: str
    status: str
    created_at: str


class PlanPageResponse(BaseModel):
    """One page of a learner's plans, newest first."""

    plans: list[PlanSummaryResponse]
    next_cursor: str | None


ProgressStatus = Literal["not_started", "in_progress", "done"]


class ProgressRequest(BaseModel):
    """A learner's status for one topic."""

    status: ProgressStatus


class ProgressResponse(BaseModel):
    """The recorded status for one topic."""

    topic_id: str
    status: str
    updated_at: str


class NextActivityResponse(BaseModel):
    """The one activity to study next, and how it was chosen."""

    plan_complete: bool
    topic_id: str | None
    title: str | None
    reason: str | None
    minutes: int | None
    source: str
    fallback_reason: str | None
    memory_records_used: int
    memory_status: str
    provider: str
    model_id: str
    prompt_version: str
    latency_ms: int
    input_tokens: int | None
    output_tokens: int | None
    model_turns: int | None


Reaction = Literal["good", "too_hard", "not_now"]
REACTION_WORDS: dict[str, str] = {
    "good": "a good pick for me",
    "too_hard": "too hard for me right now",
    "not_now": "not now",
}


class FeedbackRequest(BaseModel):
    """A learner's reaction to a suggestion."""

    topic_id: Annotated[str, Field(min_length=1, max_length=100)]
    reaction: Reaction
    note: Annotated[str | None, Field(max_length=NOTE_MAX_LENGTH)] = None


class FeedbackResponse(BaseModel):
    """Whether the reaction reached the learner's memory."""

    remembered: bool


LearnerHeader = Annotated[str | None, Header(alias="X-Learner-Id")]


def _learner(value: str | None) -> str:
    """The anonymous browser-held learner ID: identification only, not authentication."""
    try:
        learner_id = str(UUID(value or ""))
    except ValueError as error:
        raise HTTPException(status_code=400, detail="X-Learner-Id must be a UUID") from error
    # Pseudonymous: recorded in traces (ADR 0003), never in logs.
    trace.get_current_span().set_attribute("learner.id", learner_id)
    return learner_id


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _page(page: PlanPage) -> PlanPageResponse:
    return PlanPageResponse(
        plans=[PlanSummaryResponse(**summary.__dict__) for summary in page.plans],
        next_cursor=page.next_cursor,
    )


def _response(plan: StudyPlan) -> PlanResponse:
    statuses = {progress.topic_id: progress.status for progress in plan.progress}
    return PlanResponse(
        plan_id=plan.plan_id,
        correlation_id=plan.correlation_id,
        version=plan.version,
        status=plan.status,
        subject_id=plan.subject_id,
        goal=plan.goal,
        weekly_minutes=plan.weekly_minutes,
        target_weeks=plan.target_weeks,
        activities=[
            ActivityResponse(
                sequence=activity.sequence,
                topic_id=activity.topic_id,
                explanation=activity.explanation,
                suggested_minutes=activity.suggested_minutes,
                citations=[CitationResponse(**c.__dict__) for c in activity.citations],
                progress_status=statuses.get(activity.topic_id, "not_started"),
            )
            for activity in plan.activities
        ],
        generation=GenerationResponse(**plan.generation.__dict__) if plan.generation else None,
        created_at=plan.created_at,
    )


def create_app(
    repository: PlanRepository | None = None,
    explainer: PlanExplainer | None = None,
    timeout_seconds: float | None = None,
    tracer_provider: TracerProvider | None = _FROM_ENVIRONMENT,
    course_material: CourseMaterialService | None = None,
    admin_token: str | None = _FROM_ENVIRONMENT,
    chooser: ActivityChooser | None = None,
    learner_memory: LearnerMemory | None = None,
) -> FastAPI:
    """Create an application with injectable persistence, explainer and tracing.

    All configuration is read here so an invalid setting stops the API at startup.
    """
    configure_logging(os.environ)
    plan_explainer = explainer or build_explainer(os.environ)
    activity_chooser = chooser or build_chooser(os.environ)
    make_memory = learner_memory_factory(os.environ)
    explain_timeout = timeout_seconds or planner_timeout_seconds(os.environ)
    make_repository = repository_factory(os.environ)
    make_course_material = course_material_factory(os.environ, table_factory(os.environ))
    token = (
        admin_token_from(os.environ)
        if admin_token is _FROM_ENVIRONMENT
        else checked_admin_token(admin_token)
    )
    provider = (
        build_tracer_provider(os.environ)
        if tracer_provider is _FROM_ENVIRONMENT
        else tracer_provider
    )
    if provider is not None:
        install_telemetry(provider)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        # Export spans still waiting in the batch so stopping the API never drops the last traces.
        if provider is not None:
            provider.force_flush()

    application = FastAPI(title="Study Planner API", lifespan=lifespan)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_methods=["GET", "POST", "PUT", "DELETE"],
        allow_headers=["Content-Type", "Authorization", "X-Learner-Id"],
    )
    application.state.repository = repository
    application.state.course_material = course_material
    application.state.learner_memory = learner_memory

    def plans() -> PlanRepository:
        if application.state.repository is None:
            application.state.repository = make_repository()
        return cast(PlanRepository, application.state.repository)

    def material() -> CourseMaterialService:
        if application.state.course_material is None:
            application.state.course_material = make_course_material()
        return cast(CourseMaterialService, application.state.course_material)

    def memory() -> LearnerMemory:
        if application.state.learner_memory is None:
            application.state.learner_memory = make_memory()
        return cast(LearnerMemory, application.state.learner_memory)

    def owned_plan(plan_id: UUID, learner_id: str) -> StudyPlan:
        plan = plans().get(str(plan_id))
        if plan is None or plan.learner_id != learner_id:
            raise HTTPException(status_code=404, detail="Plan was not found")
        return plan

    application.include_router(admin_router(material, token))

    @application.get("/subjects", response_model=list[SubjectResponse])
    def get_subjects() -> list[SubjectResponse]:
        return [
            SubjectResponse(subject_id=item.subject_id, display_name=item.display_name)
            for item in list_curricula()
        ]

    @application.post("/plans", status_code=201, response_model=PlanResponse)
    def post_plan(
        payload: CreatePlanRequest, response: Response, x_learner_id: LearnerHeader = None
    ) -> PlanResponse:
        learner_id = _learner(x_learner_id)
        correlation_id = str(uuid4())
        request_span = trace.get_current_span()
        request_span.set_attribute("correlation_id", correlation_id)
        request_span.set_attribute("http.request.body", payload.model_dump_json())
        try:
            curriculum = get_curriculum(payload.subject_id)
        except CurriculumNotFoundError as error:
            raise HTTPException(
                status_code=404,
                detail=f"Curriculum '{payload.subject_id}' was not found",
            ) from error
        with tracer.start_as_current_span("planner.create_plan"):
            baseline = create_plan(
                PlanRequest(**payload.model_dump()),
                curriculum,
                str(uuid4()),
                correlation_id,
            )
        plan = explain_plan(
            baseline, curriculum, plan_explainer, explain_timeout, material=material()
        )
        plan = replace(plan, learner_id=learner_id, created_at=_now())
        try:
            plans().create(plan)
        except PlanAlreadyExistsError as error:
            raise HTTPException(status_code=409, detail="Plan already exists") from error
        response.headers["X-Correlation-ID"] = correlation_id
        generation = plan.generation
        assert generation is not None
        logger.info(
            "plan_created correlation_id=%s plan_id=%s source=%s provider=%s model_id=%s "
            "prompt_version=%s latency_ms=%s input_tokens=%s output_tokens=%s fallback_reason=%s "
            "searches=%s model_turns=%s",
            correlation_id,
            plan.plan_id,
            generation.source,
            generation.provider,
            generation.model_id,
            generation.prompt_version,
            generation.latency_ms,
            generation.input_tokens,
            generation.output_tokens,
            generation.fallback_reason,
            generation.searches,
            generation.model_turns,
        )
        return _traced(_response(plan), response)

    @application.get("/plans", response_model=PlanPageResponse)
    def list_plans(
        cursor: str | None = None, x_learner_id: LearnerHeader = None
    ) -> PlanPageResponse:
        learner_id = _learner(x_learner_id)
        try:
            return _page(plans().list_by_learner(learner_id, cursor=cursor))
        except InvalidCursorError as error:
            raise HTTPException(status_code=400, detail="cursor is not valid") from error

    @application.put("/plans/{plan_id}/progress/{topic_id}", response_model=ProgressResponse)
    def put_progress(
        plan_id: UUID, topic_id: str, payload: ProgressRequest, x_learner_id: LearnerHeader = None
    ) -> ProgressResponse:
        learner_id = _learner(x_learner_id)
        plan = owned_plan(plan_id, learner_id)
        if topic_id not in {activity.topic_id for activity in plan.activities}:
            raise HTTPException(status_code=404, detail="Topic was not found in this plan")
        progress = TopicProgress(topic_id, payload.status, _now())
        try:
            plans().record_progress(plan.plan_id, learner_id, progress)
        except PlanNotFoundError as error:
            raise HTTPException(status_code=404, detail="Plan was not found") from error
        logger.info(
            "progress_recorded plan_id=%s topic_id=%s status=%s",
            plan.plan_id,
            topic_id,
            progress.status,
        )
        return ProgressResponse(**progress.__dict__)

    @application.post("/plans/{plan_id}/next-activity", response_model=NextActivityResponse)
    def post_next_activity(
        plan_id: UUID, x_learner_id: LearnerHeader = None
    ) -> NextActivityResponse:
        learner_id = _learner(x_learner_id)
        plan = owned_plan(plan_id, learner_id)
        curriculum = get_curriculum(plan.subject_id)
        memories, memory_status = recall(
            memory(),
            learner_id,
            f"Study preferences for choosing the next activity toward: {plan.goal}",
        )
        with tracer.start_as_current_span("next_activity.suggest"):
            suggestion = suggest_next_activity(
                plan, curriculum, activity_chooser, tuple(memories), explain_timeout
            )
        if not suggestion.plan_complete:
            write_status = remember(
                memory(), learner_id, plan.plan_id, MemoryEvent("ASSISTANT", _said(suggestion))
            )
            if memory_status == "ok":
                memory_status = write_status
        logger.info(
            "next_activity_suggested plan_id=%s topic_id=%s source=%s fallback_reason=%s "
            "memory_status=%s memory_records_used=%s",
            plan.plan_id,
            suggestion.topic_id,
            suggestion.source,
            suggestion.fallback_reason,
            memory_status,
            suggestion.memory_records_used,
        )
        return NextActivityResponse(**suggestion.__dict__, memory_status=memory_status)

    @application.post("/plans/{plan_id}/next-activity/feedback", response_model=FeedbackResponse)
    def post_feedback(
        plan_id: UUID, payload: FeedbackRequest, x_learner_id: LearnerHeader = None
    ) -> FeedbackResponse:
        learner_id = _learner(x_learner_id)
        plan = owned_plan(plan_id, learner_id)
        if payload.topic_id not in {activity.topic_id for activity in plan.activities}:
            raise HTTPException(status_code=404, detail="Topic was not found in this plan")
        text = (
            f"My reaction to your suggestion of {topic_title(payload.topic_id)}: "
            f"{REACTION_WORDS[payload.reaction]}."
        )
        if payload.note:
            text += f" Note: {payload.note}"
        status = remember(memory(), learner_id, plan.plan_id, MemoryEvent("USER", text))
        logger.info(
            "next_activity_feedback plan_id=%s topic_id=%s reaction=%s",
            plan.plan_id,
            payload.topic_id,
            payload.reaction,
        )
        return FeedbackResponse(remembered=status == "ok")

    @application.delete("/learner/memory", status_code=204)
    def delete_learner_memory(x_learner_id: LearnerHeader = None) -> Response:
        learner_id = _learner(x_learner_id)
        try:
            forgotten = forget(memory(), learner_id)
        except Exception as error:
            logger.warning("learner_memory_forget_failed error_type=%s", type(error).__name__)
            raise HTTPException(
                status_code=503, detail="Your memory could not be erased. Please try again."
            ) from error
        logger.info(
            "learner_memory_forgotten records=%s events=%s", forgotten.records, forgotten.events
        )
        return Response(status_code=204)

    @application.get("/plans/{plan_id}", response_model=PlanResponse)
    def get_plan(plan_id: UUID, response: Response) -> PlanResponse:
        plan = plans().get(str(plan_id))
        if plan is None:
            raise HTTPException(status_code=404, detail="Plan was not found")
        response.headers["X-Correlation-ID"] = plan.correlation_id
        return _traced(_response(plan), response)

    if provider is not None:
        FastAPIInstrumentor.instrument_app(application, tracer_provider=provider)
    return application


def _said(suggestion: Suggestion) -> str:
    return (
        f"Suggested next activity: {suggestion.title}, {suggestion.minutes} minutes. "
        f"Reason: {suggestion.reason}"
    )


def _traced(body: PlanResponse, response: Response) -> PlanResponse:
    """Record the response body on the request span and expose the trace ID for lookups."""
    span = trace.get_current_span()
    span.set_attribute("http.response.body", body.model_dump_json())
    context = span.get_span_context()
    if context.is_valid:
        response.headers["X-Trace-Id"] = format(context.trace_id, "032x")
    return body


app = create_app()
