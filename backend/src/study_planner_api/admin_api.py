"""Admin API for course material (Slice 3b), protected by a shared admin token until Slice 8.

The token arrives as `Authorization: Bearer <token>`. Request headers are not recorded in traces,
and the trace sanitizer redacts bearer values in any attribute, so the token never leaves the API.
"""

import hmac
import logging
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import Annotated

from botocore.exceptions import BotoCoreError, ClientError
from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from opentelemetry import trace
from pydantic import BaseModel

from study_planner_api.course_material import (
    MAX_DOCUMENT_BYTES,
    CourseMaterialError,
    CourseMaterialService,
    IngestionJob,
    SourceRecord,
    SourceUpload,
    SourceVersionExistsError,
)
from study_planner_api.tool_gateway import ToolUnavailableError

MIN_TOKEN_LENGTH = 24
logger = logging.getLogger("study_planner_api")


class AdminConfigurationError(ValueError):
    """Raised at startup when ADMIN_TOKEN is set but too weak."""


def admin_token_from(env: Mapping[str, str]) -> str | None:
    """Read and check ADMIN_TOKEN; None disables the admin API."""
    return checked_admin_token(env.get("ADMIN_TOKEN") or None)


def checked_admin_token(token: str | None) -> str | None:
    if token is not None and len(token) < MIN_TOKEN_LENGTH:
        raise AdminConfigurationError(f"ADMIN_TOKEN must be at least {MIN_TOKEN_LENGTH} characters")
    return token


class SourceResponse(BaseModel):
    source_id: str
    title: str
    official_url: str
    version: str
    registered_at: str
    current: bool


class IngestionJobResponse(BaseModel):
    job_id: str
    status: str
    started_at: str
    updated_at: str
    statistics: dict[str, int]
    failure_reasons: list[str]


class SearchRequest(BaseModel):
    query: str
    limit: int = 5


class ChunkResponse(BaseModel):
    chunk_id: str
    text: str
    score: float
    source_id: str
    title: str
    official_url: str
    version: str


def admin_router(material: Callable[[], CourseMaterialService], token: str | None) -> APIRouter:
    """Build the /admin routes; every route requires the admin token."""
    bearer = HTTPBearer(auto_error=False)

    def require_admin(
        credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    ) -> None:
        if token is None:
            raise HTTPException(503, "Admin is disabled: set ADMIN_TOKEN (see .env.admin)")
        supplied = credentials.credentials if credentials else ""
        if not hmac.compare_digest(supplied.encode(), token.encode()):
            raise HTTPException(401, "Admin token required")

    router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])

    @router.get("/subjects/{subject_id}/sources", response_model=list[SourceResponse])
    def list_sources(subject_id: str) -> list[SourceResponse]:
        with _service_errors():
            return [_source(record) for record in material().list_sources(subject_id)]

    @router.post("/subjects/{subject_id}/sources", status_code=201, response_model=SourceResponse)
    def upload_source(
        subject_id: str,
        file: UploadFile,
        title: Annotated[str, Form()],
        official_url: Annotated[str, Form()],
        version: Annotated[str, Form()],
    ) -> SourceResponse:
        # Read one byte past the limit so an oversized file is rejected without reading it all.
        content = file.file.read(MAX_DOCUMENT_BYTES + 1)
        span = trace.get_current_span()
        span.set_attribute("course.subject_id", subject_id)
        span.set_attribute("course.version", version)
        span.set_attribute("course.document_bytes", len(content))
        with _service_errors():
            record = material().register_source(
                SourceUpload(
                    subject_id=subject_id,
                    title=title,
                    official_url=official_url,
                    version=version,
                    filename=file.filename or "",
                    content=content,
                )
            )
        span.set_attribute("course.source_id", record.source_id)
        logger.info(
            "source_registered subject_id=%s source_id=%s version=%s bytes=%s",
            subject_id,
            record.source_id,
            record.version,
            len(content),
        )
        return _source(record)

    @router.post("/ingestions", status_code=202, response_model=IngestionJobResponse)
    def start_ingestion() -> IngestionJobResponse:
        with _service_errors():
            job = material().start_ingestion()
        span = trace.get_current_span()
        span.set_attribute("ingestion.job_id", job.job_id)
        span.set_attribute("ingestion.status", job.status)
        logger.info("ingestion_started job_id=%s status=%s", job.job_id, job.status)
        return _job(job)

    @router.get("/ingestions", response_model=list[IngestionJobResponse])
    def list_ingestions() -> list[IngestionJobResponse]:
        with _service_errors():
            return [_job(job) for job in material().list_jobs()]

    @router.post("/subjects/{subject_id}/search", response_model=list[ChunkResponse])
    def search(subject_id: str, request: SearchRequest) -> list[ChunkResponse]:
        span = trace.get_current_span()
        span.set_attribute("retrieval.query", request.query)
        with _service_errors():
            chunks = material().search(subject_id, request.query, request.limit)
        span.set_attribute("retrieval.chunk_ids", [chunk.chunk_id for chunk in chunks])
        span.set_attribute("retrieval.scores", [chunk.score for chunk in chunks])
        return [ChunkResponse(**chunk.__dict__) for chunk in chunks]

    return router


@contextmanager
def _service_errors() -> Iterator[None]:
    """Map rule violations to 400/409 and AWS failures to 502 without leaking AWS details."""
    try:
        yield
    except SourceVersionExistsError as error:
        raise HTTPException(409, str(error)) from error
    except CourseMaterialError as error:
        raise HTTPException(400, str(error)) from error
    except ToolUnavailableError as error:
        logger.warning("course_material_search_unavailable")
        raise HTTPException(503, "Course material search is unavailable") from error
    except ClientError as error:
        code = error.response["Error"]["Code"]
        logger.warning("course_material_failed error_code=%s", code)
        raise HTTPException(502, f"The course material service failed ({code})") from error
    except BotoCoreError as error:
        logger.warning("course_material_failed error_type=%s", type(error).__name__)
        raise HTTPException(502, "The course material service is unreachable") from error


def _source(record: SourceRecord) -> SourceResponse:
    return SourceResponse(
        source_id=record.source_id,
        title=record.title,
        official_url=record.official_url,
        version=record.version,
        registered_at=record.registered_at,
        current=record.current,
    )


def _job(job: IngestionJob) -> IngestionJobResponse:
    return IngestionJobResponse(
        job_id=job.job_id,
        status=job.status,
        started_at=job.started_at,
        updated_at=job.updated_at,
        statistics=job.statistics,
        failure_reasons=list(job.failure_reasons),
    )
