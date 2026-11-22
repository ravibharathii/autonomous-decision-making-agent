"""HTTP contract for the GitHub study log (Slice 5b): draft, approve or reject, retry, history.

A failed or unknown send is a 502 that carries the log, so the page can show what happened.
GitHub's error text is never returned: only the status the app derived from it.
"""

from collections.abc import Callable, Mapping
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from study_planner_api.curricula import get_curriculum
from study_planner_api.domain import StudyPlan
from study_planner_api.study_log import NOTE_MAX_LENGTH, NoteRejectedError
from study_planner_api.study_log_service import (
    DailyLimitError,
    DraftExpiredError,
    HashMismatchError,
    LogNotFoundError,
    NotRetryableError,
    PendingDraftError,
    RetryTooSoonError,
    SendUnavailableError,
    StudyLog,
    StudyLogError,
    StudyLogService,
)
from study_planner_api.tool_gateway import LOCAL_REPOSITORY

NOTE_WORDS = {
    "mention": "an @mention",
    "html": "HTML",
    "link": "a link",
    "learner_id": "your learner ID",
}


class StudyLogConfigurationError(ValueError):
    """Raised at startup when the study log settings are invalid."""


def repository_name(env: Mapping[str, str]) -> str:
    """The owner/repo shown to the learner. In the cloud it must match the Terraform paths."""
    if env.get("TOOLS_BACKEND", "local").strip() != "gateway":
        return LOCAL_REPOSITORY
    name = env.get("STUDY_LOG_REPOSITORY", "").strip()
    if name.count("/") != 1 or not all(name.split("/")):
        raise StudyLogConfigurationError(
            "TOOLS_BACKEND=gateway needs STUDY_LOG_REPOSITORY=owner/repo"
        )
    return name


class DraftRequestBody(BaseModel):
    note: Annotated[str | None, Field(max_length=NOTE_MAX_LENGTH)] = None


class DecisionRequest(BaseModel):
    decision: Literal["approve", "reject"]
    content_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]


class LogEventResponse(BaseModel):
    sequence: int
    type: str
    at: str
    actor: str
    content_sha256: str
    github_status: int | None
    issue_number: int | None
    reason: str | None


class StudyLogResponse(BaseModel):
    log_id: str
    plan_id: str
    repository: str
    status: str
    title: str
    body: str
    content_sha256: str
    source: str
    fallback_reason: str | None
    provider: str
    model_id: str
    prompt_version: str
    created_at: str
    expires_at: str
    sending_at: str | None
    issue_number: int | None
    issue_url: str | None
    failure_reason: str | None
    retryable: bool
    events: list[LogEventResponse]


def _response(log: StudyLog) -> StudyLogResponse:
    fields = {name: value for name, value in log.__dict__.items() if name not in ("events",)}
    fields.pop("learner_id")
    return StudyLogResponse(
        **fields, events=[LogEventResponse(**event.__dict__) for event in log.events]
    )


def _refusal(status: int, error: StudyLogError, **extra: Any) -> HTTPException:
    detail: dict[str, Any] = {"message": str(error), **extra}
    if error.log is not None:
        detail["log"] = _response(error.log).model_dump()
    return HTTPException(status_code=status, detail=detail)


_STATUS: list[tuple[type[StudyLogError], int]] = [
    (LogNotFoundError, 404),
    (PendingDraftError, 409),
    (HashMismatchError, 409),
    (NotRetryableError, 409),
    (DraftExpiredError, 410),
    (DailyLimitError, 429),
    (SendUnavailableError, 503),
]


def _sent_or_502(log: StudyLog) -> Any:
    if log.status in ("failed", "unknown"):
        message = (
            "GitHub refused the study log."
            if log.status == "failed"
            else "We could not confirm whether GitHub created the issue. Try again to check."
        )
        detail = {"message": message, "log": _response(log).model_dump()}
        return JSONResponse(status_code=502, content={"detail": detail})
    return _response(log)


def study_log_router(
    service: Callable[[], StudyLogService],
    owned_plan: Callable[[UUID, str], StudyPlan],
    learner: Callable[[str | None], str],
    learner_header: Any,
) -> APIRouter:
    router = APIRouter(prefix="/plans/{plan_id}/study-logs")

    def refused(error: StudyLogError) -> HTTPException:
        if isinstance(error, RetryTooSoonError):
            exception = _refusal(409, error, retry_after=error.retry_after)
            exception.headers = {"Retry-After": str(error.retry_after)}
            return exception
        status = next(code for kind, code in _STATUS if isinstance(error, kind))
        return _refusal(status, error)

    @router.post("", status_code=201, response_model=StudyLogResponse)
    def post_study_log(
        plan_id: UUID, payload: DraftRequestBody, x_learner_id: learner_header = None
    ) -> StudyLogResponse:
        learner_id = learner(x_learner_id)
        plan = owned_plan(plan_id, learner_id)
        try:
            log = service().draft(
                plan, get_curriculum(plan.subject_id), learner_id, payload.note or None
            )
        except NoteRejectedError as error:
            words = NOTE_WORDS[str(error)]
            raise HTTPException(
                status_code=422, detail=f"Your note can't include {words}."
            ) from error
        except StudyLogError as error:
            raise refused(error) from error
        return _response(log)

    @router.get("", response_model=list[StudyLogResponse])
    def get_study_logs(
        plan_id: UUID, x_learner_id: learner_header = None
    ) -> list[StudyLogResponse]:
        plan = owned_plan(plan_id, learner(x_learner_id))
        return [_response(log) for log in service().history(plan)]

    @router.post("/{log_id}/decision", response_model=StudyLogResponse)
    def post_decision(
        plan_id: UUID, log_id: UUID, payload: DecisionRequest, x_learner_id: learner_header = None
    ) -> Any:
        learner_id = learner(x_learner_id)
        plan = owned_plan(plan_id, learner_id)
        try:
            log = service().decide(
                plan, str(log_id), learner_id, payload.decision, payload.content_sha256
            )
        except StudyLogError as error:
            raise refused(error) from error
        return _sent_or_502(log)

    @router.post("/{log_id}/retry", response_model=StudyLogResponse)
    def post_retry(plan_id: UUID, log_id: UUID, x_learner_id: learner_header = None) -> Any:
        learner_id = learner(x_learner_id)
        plan = owned_plan(plan_id, learner_id)
        try:
            log = service().retry(plan, str(log_id), learner_id)
        except StudyLogError as error:
            raise refused(error) from error
        return _sent_or_502(log)

    return router
