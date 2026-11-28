"""Application entry point and HTTP contracts for the Study Planner API."""

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal, cast
from uuid import UUID, uuid4

from fastapi import FastAPI, Header, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.trace import TracerProvider
from pydantic import BaseModel, Field, field_validator, model_validator

from study_planner_api.admin_api import (
    AdminConfigurationError,
    admin_router,
    admin_token_from,
    checked_admin_token,
)
from study_planner_api.agent_runtime import SESSION, learner_session
from study_planner_api.course_material import CourseMaterialService
from study_planner_api.course_material_backend import course_material_factory
from study_planner_api.curricula import (
    GENERATED_PREFIX,
    CurriculumNotFoundError,
    curated_by_name,
    curriculum_for,
    get_curriculum,
    list_curricula,
)
from study_planner_api.curriculum_generator import (
    GENERATION_TIMEOUT_SECONDS,
    CurriculumGenerationError,
    check_subject_name,
    generate_curriculum,
)
from study_planner_api.domain import (
    Curriculum,
    FocusMetadata,
    GeneratedCurriculum,
    GenerationMetadata,
    PlanPage,
    PlanRequest,
    StudyPlan,
    TopicProgress,
    TopicResources,
)
from study_planner_api.dynamodb_repository import (
    DynamoDBQuota,
    repository_factory,
    table_factory,
)
from study_planner_api.explainer import PlanExplainer, ToolGateway, explain_plan
from study_planner_api.focus import FOCUS_TIMEOUT_SECONDS, pick_focus
from study_planner_api.guardrail import (
    Guard,
    GuardrailBlockedError,
    Source,
    checked,
    guard_from,
    refusal,
)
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
from study_planner_api.model_catalog import (
    UnknownModelError,
    catalog_model,
    default_model,
    plan_cost_micro_usd,
    priced_models,
    prices_factory,
)
from study_planner_api.next_activity import (
    ActivityChooser,
    Suggestion,
    suggest_next_activity,
    topic_title,
)
from study_planner_api.planner import create_plan, topics_of
from study_planner_api.providers import AgentFactory, ModelAgents, planner_timeout_seconds
from study_planner_api.repository import (
    InvalidCursorError,
    PlanAlreadyExistsError,
    PlanNotFoundError,
    PlanRepository,
    VersionConflictError,
)
from study_planner_api.resources import (
    PICK_TIMEOUT_SECONDS,
    YOUTUBE_DAILY_LIMIT,
    Quota,
    ResourcesUnavailableError,
    ResourceTools,
    find_resources,
)
from study_planner_api.revision import (
    MAX_VERSIONS,
    REASON_MAX_LENGTH,
    NothingLeftError,
    RevisionChanges,
    changed_constraints,
    revise_plan,
)
from study_planner_api.study_log import StudyLogDrafter
from study_planner_api.study_log_api import repository_name, study_log_router
from study_planner_api.study_log_repository import DynamoDBStudyLogRepository
from study_planner_api.study_log_service import AppTools, StudyLogRepository, StudyLogService
from study_planner_api.telemetry import build_tracer_provider, install_telemetry
from study_planner_api.tool_gateway import tool_gateway_factory

logger = logging.getLogger("study_planner_api")
tracer = trace.get_tracer("study_planner_api")

_FROM_ENVIRONMENT: Any = object()

__all__ = ["AdminConfigurationError", "create_app"]
BLOCKED_BODY = "[blocked_by_guardrail]"


class CreatePlanRequest(BaseModel):
    """Public request contract for creating a study plan: a curated subject_id, or a typed
    subject_name (Slice 5e), never both."""

    subject_id: Annotated[str | None, Field(min_length=1)] = None
    subject_name: str | None = None
    goal: Annotated[str, Field(min_length=1, max_length=500)]
    weekly_minutes: Annotated[int, Field(gt=0)]
    target_weeks: Annotated[int, Field(gt=0)]
    model_id: Annotated[str | None, Field(min_length=1, max_length=200)] = None

    @field_validator("subject_name")
    @classmethod
    def _allowed_subject(cls, value: str | None) -> str | None:
        return None if value is None else check_subject_name(value)

    @model_validator(mode="after")
    def _one_subject(self) -> "CreatePlanRequest":
        if (self.subject_id is None) == (self.subject_name is None):
            raise ValueError("Give exactly one of subject_id and subject_name")
        return self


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


class UpdateResponse(BaseModel):
    """A recent AWS What's New announcement attached to a topic."""

    update_id: str
    title: str
    url: str
    published: str


class ResourcePickResponse(BaseModel):
    """One free resource for a topic (Slice 5f); the URL was built by code from the ID."""

    kind: str
    title: str
    source: str
    url: str
    reason: str


class TopicResourcesResponse(BaseModel):
    """A topic's free resources and how they were chosen (Slice 5f)."""

    topic_id: str
    picks: list[ResourcePickResponse]
    source: str
    fallback_reason: str | None
    missing: list[str]
    videos: str
    found_at: str
    model_id: str
    cost_usd: float | None


class ActivityResponse(BaseModel):
    """Public representation of an ordered study activity."""

    sequence: int
    topic_id: str
    explanation: str | None
    suggested_minutes: int | None
    citations: list[CitationResponse]
    updates: list[UpdateResponse]
    progress_status: str
    resources: TopicResourcesResponse | None = None  # Slice 5f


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
    cost_usd: float | None = None
    price_as_of: str | None = None


class CatalogModelResponse(BaseModel):
    """One model in the dropdown (Slice 5c)."""

    model_id: str
    label: str
    provider: str
    open_weights: bool
    default: bool
    input_per_million: float | None
    output_per_million: float | None
    estimated_plan_cost_usd: float | None


class ModelListResponse(BaseModel):
    """The curated models, most expensive estimated plan first."""

    models: list[CatalogModelResponse]
    prices_as_of: str | None
    runs_on: str  # bedrock runs the chosen model; fake and ollama run their own


class ConstraintChangeResponse(BaseModel):
    """One learner constraint a revision changed."""

    field: str
    before: str
    after: str


class TopicMinutesChangeResponse(BaseModel):
    """A topic whose suggested minutes changed in a revision."""

    topic_id: str
    before: int | None
    after: int | None


class WhatChangedResponse(BaseModel):
    """What a revision changed, computed by code against the previous version."""

    constraints: list[ConstraintChangeResponse]
    topics: list[TopicMinutesChangeResponse]
    frozen_topics: list[str]
    topics_added: list[str] = []
    topics_removed: list[str] = []


class PlanTopicResponse(BaseModel):
    """A topic as the plan version stored it (Slice 5d)."""

    topic_id: str
    title: str
    prerequisites: list[str]


class FocusResponse(BaseModel):
    """The curated topic the goal picked, and how (Slice 5d)."""

    topic_id: str
    title: str
    reason: str
    source: str
    method: str
    fallback_reason: str | None
    provider: str
    model_id: str


class CurriculumResponse(BaseModel):
    """Where the plan's topics came from (Slice 5e): curated, or generated by a model."""

    source: Literal["curated", "generated"]
    subject_name: str | None
    generator_model: str | None = None
    method: str | None = None
    attempts: int | None = None


class PlanResponse(BaseModel):
    """Public representation of a persisted plan version."""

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
    latest_version: int
    reason: str | None
    what_changed: WhatChangedResponse | None
    model_id: str | None = None
    topics: list[PlanTopicResponse] = []
    focus: FocusResponse | None = None
    subject_topic_count: int | None = None
    curriculum: CurriculumResponse | None = None


class RevisionRequest(BaseModel):
    """A learner's request for a new version. Omitted fields keep their current value."""

    @model_validator(mode="before")
    @classmethod
    def _subject_is_fixed(cls, data: Any) -> Any:
        if isinstance(data, dict) and ({"subject_id", "subject_name"} & data.keys()):
            raise ValueError("The subject of a plan cannot change: create a new plan")
        return data

    expected_version: Annotated[int, Field(ge=1)]
    weekly_minutes: Annotated[int | None, Field(gt=0)] = None
    target_weeks: Annotated[int | None, Field(gt=0)] = None
    goal: Annotated[str | None, Field(min_length=1, max_length=500)] = None
    reason: Annotated[str | None, Field(max_length=REASON_MAX_LENGTH)] = None

    @field_validator("reason")
    @classmethod
    def _blank_reason_is_none(cls, value: str | None) -> str | None:
        return value.strip() or None if value is not None else None


class VersionSummaryResponse(BaseModel):
    """One entry in a plan's version history."""

    version: int
    created_at: str | None
    reason: str | None
    weekly_minutes: int
    target_weeks: int
    goal: str


STALE_VERSION = "This plan changed. Reload to see the latest version."
CURRICULUM_FAILED = "We could not build a curriculum for this subject. Try rephrasing it."
CONSTRAINT_WORDS = {
    "weekly_minutes": "minutes per week",
    "target_weeks": "target weeks",
    "goal": "goal",
}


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


def _resources_response(found: TopicResources) -> TopicResourcesResponse:
    return TopicResourcesResponse(
        topic_id=found.topic_id,
        picks=[
            ResourcePickResponse(
                kind=p.kind, title=p.title, source=p.source, url=p.url, reason=p.reason
            )
            for p in found.picks
        ],
        source=found.source,
        fallback_reason=found.fallback_reason,
        missing=list(found.missing),
        videos=found.videos,
        found_at=found.found_at,
        model_id=found.model_id,
        cost_usd=_usd(found.cost_micro_usd),
    )


def _response(plan: StudyPlan) -> PlanResponse:
    statuses = {progress.topic_id: progress.status for progress in plan.progress}
    resources = {found.topic_id: found for found in plan.resources}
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
                updates=[UpdateResponse(**u.__dict__) for u in activity.updates],
                progress_status=statuses.get(activity.topic_id, "not_started"),
                resources=(
                    _resources_response(resources[activity.topic_id])
                    if activity.topic_id in resources
                    else None
                ),
            )
            for activity in plan.activities
        ],
        generation=_generation_response(plan.generation) if plan.generation else None,
        created_at=plan.created_at,
        latest_version=plan.latest_version or plan.version,
        reason=plan.reason,
        what_changed=(
            WhatChangedResponse(
                constraints=[ConstraintChangeResponse(**c.__dict__) for c in what.constraints],
                topics=[TopicMinutesChangeResponse(**c.__dict__) for c in what.topics],
                frozen_topics=list(what.frozen_topics),
                topics_added=list(what.topics_added),
                topics_removed=list(what.topics_removed),
            )
            if (what := plan.what_changed)
            else None
        ),
        model_id=plan.model_id,
        **_shape(plan),
    )


def _curriculum_response(plan: StudyPlan, curriculum: Curriculum | None) -> CurriculumResponse:
    generated = plan.curriculum
    if generated is None:
        return CurriculumResponse(
            source="curated", subject_name=curriculum.display_name if curriculum else None
        )
    return CurriculumResponse(
        source="generated",
        subject_name=generated.subject_name,
        generator_model=generated.generator_model,
        method=generated.method,
        attempts=generated.attempts,
    )


def _shape(plan: StudyPlan) -> dict[str, Any]:
    """Slice 5d: the version's topics (derived for older plans), its focus and the subject size.
    Slice 5e: where the curriculum came from."""
    try:
        curriculum = curriculum_for(plan)
    except CurriculumNotFoundError:
        return {
            "topics": [PlanTopicResponse(**t.__dict__) for t in plan.topics],
            "curriculum": _curriculum_response(plan, None),
        }
    topics = topics_of(plan, curriculum)
    titles = {topic.topic_id: topic.title for topic in topics}
    focus = plan.focus
    return {
        "topics": [
            PlanTopicResponse(
                topic_id=t.topic_id, title=t.title, prerequisites=list(t.prerequisites)
            )
            for t in topics
        ],
        "focus": (
            FocusResponse(
                topic_id=focus.topic_id,
                title=titles.get(focus.topic_id, "Whole subject"),
                reason=focus.reason,
                source=focus.source,
                method=focus.method,
                fallback_reason=focus.fallback_reason,
                provider=focus.provider,
                model_id=focus.model_id,
            )
            if focus
            else None
        ),
        "subject_topic_count": len(curriculum.topics),
        "curriculum": _curriculum_response(plan, curriculum),
    }


def _usd(micro: int | None) -> float | None:
    return None if micro is None else round(micro / 1_000_000, 6)


def _generation_response(generation: GenerationMetadata) -> GenerationResponse:
    fields = dict(generation.__dict__)
    cost = fields.pop("cost_micro_usd")
    return GenerationResponse(**fields, cost_usd=_usd(cost))


def create_app(
    repository: PlanRepository | None = None,
    explainer: PlanExplainer | None = None,
    timeout_seconds: float | None = None,
    tracer_provider: TracerProvider | None = _FROM_ENVIRONMENT,
    course_material: CourseMaterialService | None = None,
    admin_token: str | None = _FROM_ENVIRONMENT,
    chooser: ActivityChooser | None = None,
    learner_memory: LearnerMemory | None = None,
    tools: ToolGateway | None = None,
    study_logs: StudyLogRepository | None = None,
    drafter: StudyLogDrafter | None = None,
    agents: Any = None,
    resource_quota: Quota | None = None,
    guard: Guard | None = None,
) -> FastAPI:
    """Create an application with injectable persistence, explainer and tracing.

    All configuration is read here so an invalid setting stops the API at startup.
    """
    configure_logging(os.environ)
    # Slice 5c: every agent runs on the plan's model (one agent set per catalog model).
    agent_factory = agents or AgentFactory(os.environ, explainer, chooser, drafter)
    runs_on = getattr(agent_factory, "provider", "fake")
    initial_guard = guard or guard_from(os.environ, runs_on)  # Slice 6b
    make_prices = prices_factory(os.environ)
    price_source: list[Any] = []

    def prices() -> Any:
        if not price_source:
            price_source.append(make_prices())
        return price_source[0].prices()

    def priced_curriculum(generated: GeneratedCurriculum, model_id: str) -> GeneratedCurriculum:
        """The generation's own cost, recorded with the curriculum (Bedrock runs only)."""
        if generated.provider != "bedrock":
            return generated
        table = prices()
        cost = plan_cost_micro_usd(
            table.prices.get(model_id), generated.input_tokens, generated.output_tokens
        )
        return replace(
            generated, cost_micro_usd=cost, price_as_of=table.as_of if cost is not None else None
        )

    def agents_for(plan: StudyPlan) -> ModelAgents:
        return cast(ModelAgents, agent_factory.for_model(plan.model_id or default_model().model_id))

    def costed(
        generation: GenerationMetadata | None,
        model_id: str,
        focus: FocusMetadata | None = None,
        generated: GeneratedCurriculum | None = None,
    ) -> GenerationMetadata | None:
        """Tokens x live prices, only for runs on Bedrock (the chosen model really ran). The
        focus pick's tokens (Slice 5d) and, on version 1, the curriculum generation's tokens
        (Slice 5e) are part of the plan's cost."""
        if generation is None or generation.provider != "bedrock":
            return generation
        table = prices()
        extra_in = (focus.input_tokens or 0) if focus else 0
        extra_out = (focus.output_tokens or 0) if focus else 0
        if generated is not None:
            extra_in += generated.input_tokens or 0
            extra_out += generated.output_tokens or 0
        cost = plan_cost_micro_usd(
            table.prices.get(model_id),
            None if generation.input_tokens is None else generation.input_tokens + extra_in,
            None if generation.output_tokens is None else generation.output_tokens + extra_out,
        )
        return replace(
            generation, cost_micro_usd=cost, price_as_of=table.as_of if cost is not None else None
        )

    study_log_repository = repository_name(os.environ)
    make_memory = learner_memory_factory(os.environ)
    subjects = [curriculum.subject_id for curriculum in list_curricula()]
    make_tools = tool_gateway_factory(os.environ, subjects)
    shared: list[ToolGateway] = [tools] if tools is not None else []

    def shared_tools() -> ToolGateway:
        """One tools client for course search and updates: one discovery per process."""
        if not shared:
            shared.append(make_tools())
        return shared[0]

    explain_timeout = timeout_seconds or planner_timeout_seconds(os.environ)
    make_repository = repository_factory(os.environ)
    make_table = table_factory(os.environ)
    make_course_material = course_material_factory(
        os.environ, table_factory(os.environ), shared_tools
    )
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

    @application.middleware("http")
    async def agent_session(request: Request, call_next: Any) -> Any:
        """Slice 7: the learner's AgentCore Runtime session for this request's agent calls."""
        learner = request.headers.get("x-learner-id")
        token = SESSION.set(learner_session(learner) if learner else None)
        try:
            return await call_next(request)
        finally:
            SESSION.reset(token)

    application.state.repository = repository
    application.state.course_material = course_material
    application.state.learner_memory = learner_memory
    application.state.tools = tools
    application.state.study_logs = study_logs
    application.state.study_log_service = None
    application.state.resource_quota = resource_quota
    application.state.guard = initial_guard

    def current_guard() -> Guard:
        return cast(Guard, application.state.guard)

    def screened(where: str, text: str, what: str, source: Source = "INPUT") -> str:
        """The text to use, masked in enforce mode; a blocked request never keeps its text in
        the trace (Slice 6b, D6)."""
        try:
            return checked(current_guard(), where, source, text, what)
        except GuardrailBlockedError:
            trace.get_current_span().set_attribute("http.request.body", BLOCKED_BODY)
            raise

    @application.exception_handler(GuardrailBlockedError)
    async def guardrail_refusal(_: Request, error: GuardrailBlockedError) -> JSONResponse:
        status, detail = refusal(error)
        return JSONResponse(status_code=status, content={"detail": detail})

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

    def read_tools() -> ToolGateway:
        if application.state.tools is None:
            application.state.tools = shared_tools()
        return cast(ToolGateway, application.state.tools)

    def quota() -> Quota:
        """The daily YouTube limit, shared through the plan table (Slice 5f)."""
        if application.state.resource_quota is None:
            application.state.resource_quota = DynamoDBQuota(make_table(), YOUTUBE_DAILY_LIMIT)
        return cast(Quota, application.state.resource_quota)

    def owned_plan(plan_id: UUID, learner_id: str) -> StudyPlan:
        plan = plans().get(str(plan_id))
        if plan is None or plan.learner_id != learner_id:
            raise HTTPException(status_code=404, detail="Plan was not found")
        return plan

    def study_log_service() -> StudyLogService:
        """One service per process; the GitHub tools share the tools client's discovery."""
        if application.state.study_log_service is None:
            if application.state.study_logs is None:
                application.state.study_logs = DynamoDBStudyLogRepository(make_table())
            application.state.study_log_service = StudyLogService(
                application.state.study_logs,
                lambda: cast(AppTools, read_tools()),
                lambda plan: agents_for(plan).drafter,
                explain_timeout,
                study_log_repository,
                guard=current_guard,
            )
        return cast(StudyLogService, application.state.study_log_service)

    application.include_router(admin_router(material, token))
    application.include_router(
        study_log_router(study_log_service, owned_plan, _learner, LearnerHeader)
    )

    @application.get("/subjects", response_model=list[SubjectResponse])
    def get_subjects() -> list[SubjectResponse]:
        return [
            SubjectResponse(subject_id=item.subject_id, display_name=item.display_name)
            for item in list_curricula()
        ]

    @application.get("/models", response_model=ModelListResponse)
    def get_models() -> ModelListResponse:
        table = prices()
        return ModelListResponse(
            models=[
                CatalogModelResponse(
                    model_id=item.model.model_id,
                    label=item.model.label,
                    provider=item.model.provider,
                    open_weights=item.model.open_weights,
                    default=item.model.default,
                    input_per_million=item.price.input_per_million if item.price else None,
                    output_per_million=item.price.output_per_million if item.price else None,
                    estimated_plan_cost_usd=_usd(item.estimated_plan_micro_usd),
                )
                for item in priced_models(table)
            ],
            prices_as_of=table.as_of,
            runs_on=runs_on,
        )

    def generated_curriculum(subject_name: str, goal: str, model_id: str) -> GeneratedCurriculum:
        """Generate and check a curriculum, or answer 422 with nothing stored (AC-03)."""
        try:
            return generate_curriculum(
                subject_name,
                goal,
                agent_factory.for_model(model_id).curriculum,
                GENERATION_TIMEOUT_SECONDS,
            )
        except CurriculumGenerationError as error:
            raise HTTPException(status_code=422, detail=CURRICULUM_FAILED) from error

    @application.post("/plans", status_code=201, response_model=PlanResponse)
    def post_plan(
        payload: CreatePlanRequest, response: Response, x_learner_id: LearnerHeader = None
    ) -> PlanResponse:
        learner_id = _learner(x_learner_id)
        correlation_id = str(uuid4())
        request_span = trace.get_current_span()
        request_span.set_attribute("correlation_id", correlation_id)
        request_span.set_attribute("http.request.body", payload.model_dump_json())
        model_id = payload.model_id or default_model().model_id
        try:
            catalog_model(model_id)
        except UnknownModelError as error:
            raise HTTPException(
                status_code=422, detail=f"Model '{model_id}' is not offered"
            ) from error
        request_span.set_attribute("plan.model_id", model_id)
        goal = screened("plan.goal", payload.goal, "goal")
        generated: GeneratedCurriculum | None = None
        if payload.subject_name is not None:
            subject_name = screened("plan.subject", payload.subject_name, "subject")
            curated = curated_by_name(subject_name)
            if curated is not None:
                curriculum = curated
            else:
                generated = generated_curriculum(subject_name, goal, model_id)
                titles = [generated.subject_name, *(topic.label for topic in generated.topics)]
                screened("plan.curriculum", "\n".join(titles), "subject", "OUTPUT")
                curriculum = Curriculum(
                    f"{GENERATED_PREFIX}{uuid4()}", generated.subject_name, generated.topics
                )
        else:
            try:
                curriculum = get_curriculum(cast(str, payload.subject_id))
            except CurriculumNotFoundError as error:
                raise HTTPException(
                    status_code=404,
                    detail=f"Curriculum '{payload.subject_id}' was not found",
                ) from error
        request_span.set_attribute(
            "plan.curriculum_source", "generated" if generated else "curated"
        )
        with tracer.start_as_current_span("planner.create_plan"):
            focus = pick_focus(
                goal,
                curriculum,
                agent_factory.for_model(model_id).focus,
                FOCUS_TIMEOUT_SECONDS,
            )
            baseline = create_plan(
                PlanRequest(
                    curriculum.subject_id,
                    goal,
                    payload.weekly_minutes,
                    payload.target_weeks,
                ),
                curriculum,
                str(uuid4()),
                correlation_id,
                focus_topic_id=focus.topic_id,
            )
        # A generated subject has no approved material: no course search, no AWS updates (D4).
        plan = explain_plan(
            baseline,
            curriculum,
            agent_factory.for_model(model_id).explainer,
            explain_timeout,
            material=material() if generated is None else None,
            tools=read_tools() if generated is None else None,
            guard=current_guard(),
        )
        plan = replace(
            plan,
            learner_id=learner_id,
            created_at=_now(),
            model_id=model_id,
            generation=costed(plan.generation, model_id, focus, generated),
            focus=focus,
            curriculum=priced_curriculum(generated, model_id) if generated else None,
        )
        cost = plan.generation.cost_micro_usd if plan.generation else None
        request_span.set_attribute("plan.cost_usd", _usd(cost) or 0.0)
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
        curriculum = curriculum_for(plan)
        memories, memory_status = recall(
            memory(),
            learner_id,
            f"Study preferences for choosing the next activity toward: {plan.goal}",
        )
        with tracer.start_as_current_span("next_activity.suggest"):
            suggestion = suggest_next_activity(
                plan, curriculum, agents_for(plan).chooser, tuple(memories), explain_timeout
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

    @application.post(
        "/plans/{plan_id}/topics/{topic_id}/resources", response_model=TopicResourcesResponse
    )
    def post_resources(
        plan_id: UUID, topic_id: str, x_learner_id: LearnerHeader = None
    ) -> TopicResourcesResponse:
        """Slice 5f: free resources for one topic, found on demand and stored (D1, D6)."""
        learner_id = _learner(x_learner_id)
        plan = owned_plan(plan_id, learner_id)
        if topic_id not in {activity.topic_id for activity in plan.activities}:
            raise HTTPException(status_code=404, detail="Topic was not found in this plan")
        stored = next((r for r in plan.resources if r.topic_id == topic_id), None)
        if stored is not None and _fresh(stored.found_at):
            return _resources_response(stored)
        curriculum = curriculum_for(plan)
        title = next(t.title for t in topics_of(plan, curriculum) if t.topic_id == topic_id)
        model_id = plan.model_id or default_model().model_id
        try:
            found = find_resources(
                topic_id,
                title,
                curriculum.display_name,
                plan.goal,
                cast(ResourceTools, read_tools()),
                agents_for(plan).resources,
                quota(),
                PICK_TIMEOUT_SECONDS,
                now=_now(),
            )
        except ResourcesUnavailableError as error:
            raise HTTPException(
                status_code=503, detail="Free resources are unavailable right now."
            ) from error
        if found.provider == "bedrock":
            table = prices()
            cost = plan_cost_micro_usd(
                table.prices.get(model_id), found.input_tokens, found.output_tokens
            )
            found = replace(
                found, cost_micro_usd=cost, price_as_of=table.as_of if cost is not None else None
            )
        guard = current_guard()
        kept = tuple(
            pick
            for pick in found.picks
            if not guard.check("resources.pick", "OUTPUT", f"{pick.title}\n{pick.reason}").blocked
        )
        found = replace(found, picks=kept)  # a blocked title or reason is never shown (6b)
        if found.picks:
            try:
                plans().put_resources(plan.plan_id, learner_id, found)
            except PlanNotFoundError as error:
                raise HTTPException(status_code=404, detail="Plan was not found") from error
        return _resources_response(found)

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
            text += f" Note: {screened('feedback.note', payload.note, 'note')}"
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

    @application.post("/plans/{plan_id}/revisions", status_code=201, response_model=PlanResponse)
    def post_revision(
        plan_id: UUID,
        payload: RevisionRequest,
        response: Response,
        x_learner_id: LearnerHeader = None,
    ) -> PlanResponse:
        learner_id = _learner(x_learner_id)
        current = owned_plan(plan_id, learner_id)
        goal = screened("revision.goal", payload.goal, "goal") if payload.goal else payload.goal
        reason = screened("revision.reason", payload.reason, "reason") if payload.reason else None
        changes = RevisionChanges(payload.weekly_minutes, payload.target_weeks, goal, reason)
        if not changed_constraints(current, changes) and reason is None:
            raise HTTPException(
                status_code=422, detail="Change at least one value or give a reason"
            )
        with tracer.start_as_current_span("plan.revise") as span:
            span.set_attribute("revision.from_version", payload.expected_version)
            span.set_attribute("revision.reason.content", reason or "")

            def conflict(message: str, result: str = "conflict") -> HTTPException:
                span.set_attribute("revision.result", result)
                detail = {"message": message, "current_version": current.version}
                return HTTPException(status_code=409, detail=detail)

            if payload.expected_version != current.version:
                raise conflict(STALE_VERSION)
            if current.version >= MAX_VERSIONS:
                raise conflict(f"This plan has reached {MAX_VERSIONS} versions.", "version_limit")
            correlation_id = str(uuid4())
            try:
                curriculum = curriculum_for(current)
                # A generated subject (Slice 5e) re-plans over its stored topics, no tools (D9).
                curated = current.curriculum is None
                new_focus = (
                    pick_focus(
                        goal,
                        curriculum,
                        agents_for(current).focus,
                        FOCUS_TIMEOUT_SECONDS,
                    )
                    if goal and goal != current.goal
                    else None
                )
                revised = revise_plan(
                    current,
                    changes,
                    curriculum,
                    agents_for(current).explainer,
                    explain_timeout,
                    material() if curated else None,
                    correlation_id,
                    _now(),
                    read_tools() if curated else None,
                    focus=new_focus,
                    guard=current_guard(),
                )
            except NothingLeftError as error:
                raise conflict(
                    "Nothing left to re-plan: every topic is done.", "nothing_left"
                ) from error
            revised = replace(
                revised,
                model_id=current.model_id,
                generation=costed(
                    revised.generation, current.model_id or default_model().model_id, new_focus
                ),
            )
            span.set_attribute("revision.to_version", revised.version)
            try:
                plans().create_version(revised, payload.expected_version)
            except VersionConflictError as error:
                raise conflict(STALE_VERSION) from error
            span.set_attribute("revision.result", "created")
        remember(memory(), learner_id, current.plan_id, MemoryEvent("USER", _revised(revised)))
        generation = revised.generation
        assert generation is not None
        logger.info(
            "plan_revised plan_id=%s from_version=%s to_version=%s source=%s fallback_reason=%s",
            revised.plan_id,
            current.version,
            revised.version,
            generation.source,
            generation.fallback_reason,
        )
        response.headers["X-Correlation-ID"] = correlation_id
        return _traced(_response(revised), response)

    @application.get("/plans/{plan_id}/versions", response_model=list[VersionSummaryResponse])
    def get_versions(plan_id: UUID) -> list[VersionSummaryResponse]:
        versions = plans().list_versions(str(plan_id))
        if versions is None:
            raise HTTPException(status_code=404, detail="Plan was not found")
        return [VersionSummaryResponse(**summary.__dict__) for summary in versions]

    @application.get("/plans/{plan_id}/versions/{version}", response_model=PlanResponse)
    def get_plan_version(plan_id: UUID, version: int, response: Response) -> PlanResponse:
        plan = plans().get_version(str(plan_id), version)
        if plan is None:
            raise HTTPException(status_code=404, detail="Version was not found")
        response.headers["X-Correlation-ID"] = plan.correlation_id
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


def _revised(plan: StudyPlan) -> str:
    """The revision as the learner's own words, for the next-activity agent's memory."""
    text = "I revised my plan."
    if plan.reason:
        text += f" Reason: {plan.reason.rstrip('.')}."
    changes = plan.what_changed.constraints if plan.what_changed else ()
    if changes:
        text += " Changes: " + "; ".join(
            f"{CONSTRAINT_WORDS[c.field]} {c.before} → {c.after}" for c in changes
        )
        text += "."
    return text


RESOURCES_MAX_AGE = timedelta(days=30)


def _fresh(found_at: str) -> bool:
    """Stored picks are reused for 30 days (D6)."""
    try:
        found = datetime.fromisoformat(found_at.replace("Z", "+00:00"))
    except ValueError:
        return False
    return datetime.now(UTC) - found < RESOURCES_MAX_AGE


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
