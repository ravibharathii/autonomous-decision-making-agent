"""Application entry point and HTTP contracts for the Study Planner API."""

import logging
from typing import Annotated, cast
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from study_planner_api.curricula import CurriculumNotFoundError, get_curriculum, list_curricula
from study_planner_api.domain import PlanRequest, StudyPlan
from study_planner_api.dynamodb_repository import DynamoDBPlanRepository
from study_planner_api.planner import create_plan
from study_planner_api.repository import PlanAlreadyExistsError, PlanRepository

logger = logging.getLogger("study_planner_api")


class CreatePlanRequest(BaseModel):
    """Public request contract for creating a study plan."""

    subject_id: Annotated[str, Field(min_length=1)]
    goal: Annotated[str, Field(min_length=1)]
    weekly_minutes: Annotated[int, Field(gt=0)]
    target_weeks: Annotated[int, Field(gt=0)]


class SubjectResponse(BaseModel):
    """Public representation of a configured subject."""

    subject_id: str
    display_name: str


class ActivityResponse(BaseModel):
    """Public representation of an ordered study activity."""

    sequence: int
    topic_id: str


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
        activities=[ActivityResponse(**activity.__dict__) for activity in plan.activities],
    )


def create_app(repository: PlanRepository | None = None) -> FastAPI:
    """Create an application with an injectable authoritative repository."""
    application = FastAPI(title="Study Planner API")
    application.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    application.state.repository = repository

    def plans() -> PlanRepository:
        if application.state.repository is None:
            application.state.repository = DynamoDBPlanRepository.from_environment()
        return cast(PlanRepository, application.state.repository)

    @application.get("/subjects", response_model=list[SubjectResponse])
    def get_subjects() -> list[SubjectResponse]:
        return [
            SubjectResponse(subject_id=item.subject_id, display_name=item.display_name)
            for item in list_curricula()
        ]

    @application.post("/plans", status_code=201, response_model=PlanResponse)
    def post_plan(payload: CreatePlanRequest, response: Response) -> PlanResponse:
        correlation_id = str(uuid4())
        try:
            curriculum = get_curriculum(payload.subject_id)
        except CurriculumNotFoundError as error:
            raise HTTPException(
                status_code=404,
                detail=f"Curriculum '{payload.subject_id}' was not found",
            ) from error
        plan = create_plan(
            PlanRequest(**payload.model_dump()),
            curriculum,
            str(uuid4()),
            correlation_id,
        )
        try:
            plans().create(plan)
        except PlanAlreadyExistsError as error:
            raise HTTPException(status_code=409, detail="Plan already exists") from error
        response.headers["X-Correlation-ID"] = correlation_id
        logger.info("plan_created correlation_id=%s plan_id=%s", correlation_id, plan.plan_id)
        return _response(plan)

    @application.get("/plans/{plan_id}", response_model=PlanResponse)
    def get_plan(plan_id: UUID, response: Response) -> PlanResponse:
        plan = plans().get(str(plan_id))
        if plan is None:
            raise HTTPException(status_code=404, detail="Plan was not found")
        response.headers["X-Correlation-ID"] = plan.correlation_id
        return _response(plan)

    return application


app = create_app()

