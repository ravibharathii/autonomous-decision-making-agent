"""Application entry point and HTTP contracts for the Study Planner API."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any, cast
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Response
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
from study_planner_api.domain import PlanRequest, StudyPlan
from study_planner_api.dynamodb_repository import repository_factory, table_factory
from study_planner_api.explainer import PlanExplainer, explain_plan
from study_planner_api.logging_config import configure_logging
from study_planner_api.planner import create_plan
from study_planner_api.providers import build_explainer, planner_timeout_seconds
from study_planner_api.repository import PlanAlreadyExistsError, PlanRepository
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


def _response(plan: StudyPlan) -> PlanResponse:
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
            )
            for activity in plan.activities
        ],
        generation=GenerationResponse(**plan.generation.__dict__) if plan.generation else None,
    )


def create_app(
    repository: PlanRepository | None = None,
    explainer: PlanExplainer | None = None,
    timeout_seconds: float | None = None,
    tracer_provider: TracerProvider | None = _FROM_ENVIRONMENT,
    course_material: CourseMaterialService | None = None,
    admin_token: str | None = _FROM_ENVIRONMENT,
) -> FastAPI:
    """Create an application with injectable persistence, explainer and tracing.

    All configuration is read here so an invalid setting stops the API at startup.
    """
    configure_logging(os.environ)
    plan_explainer = explainer or build_explainer(os.environ)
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
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type", "Authorization"],
    )
    application.state.repository = repository
    application.state.course_material = course_material

    def plans() -> PlanRepository:
        if application.state.repository is None:
            application.state.repository = make_repository()
        return cast(PlanRepository, application.state.repository)

    def material() -> CourseMaterialService:
        if application.state.course_material is None:
            application.state.course_material = make_course_material()
        return cast(CourseMaterialService, application.state.course_material)

    application.include_router(admin_router(material, token))

    @application.get("/subjects", response_model=list[SubjectResponse])
    def get_subjects() -> list[SubjectResponse]:
        return [
            SubjectResponse(subject_id=item.subject_id, display_name=item.display_name)
            for item in list_curricula()
        ]

    @application.post("/plans", status_code=201, response_model=PlanResponse)
    def post_plan(payload: CreatePlanRequest, response: Response) -> PlanResponse:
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


def _traced(body: PlanResponse, response: Response) -> PlanResponse:
    """Record the response body on the request span and expose the trace ID for lookups."""
    span = trace.get_current_span()
    span.set_attribute("http.response.body", body.model_dump_json())
    context = span.get_span_context()
    if context.is_valid:
        response.headers["X-Trace-Id"] = format(context.trace_id, "032x")
    return body


app = create_app()
