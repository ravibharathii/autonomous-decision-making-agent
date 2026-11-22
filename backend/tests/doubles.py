"""In-memory test doubles that implement the production course material ports."""

from dataclasses import replace
from typing import Any

from study_planner_api.course_material import (
    CourseMaterialService,
    IngestionJob,
    RetrievedChunk,
    SourceRecord,
    SourceVersionExistsError,
    document_metadata,
    mark_current,
)
from study_planner_api.domain import PlanPage, PlanSummary, StudyPlan, TopicProgress
from study_planner_api.repository import (
    PLANS_PAGE_SIZE,
    InvalidCursorError,
    PlanAlreadyExistsError,
    PlanNotFoundError,
)

LEARNER_ID = "6f1c2b9e-1d2a-4c3b-8e7f-0a1b2c3d4e5f"
LEARNER_HEADERS = {"X-Learner-Id": LEARNER_ID}


class FakePlanRepository:
    """In-memory plan repository implementing the production contract (list is newest first)."""

    def __init__(self) -> None:
        self.plans: dict[str, StudyPlan] = {}

    def create(self, plan: StudyPlan) -> None:
        if plan.plan_id in self.plans:
            raise PlanAlreadyExistsError(plan.plan_id)
        self.plans[plan.plan_id] = plan

    def get(self, plan_id: str) -> StudyPlan | None:
        return self.plans.get(plan_id)

    def list_by_learner(
        self, learner_id: str, cursor: str | None = None, limit: int = PLANS_PAGE_SIZE
    ) -> PlanPage:
        mine = sorted(
            (p for p in self.plans.values() if p.learner_id == learner_id and p.created_at),
            key=lambda p: f"{p.created_at}#{p.plan_id}",
            reverse=True,
        )
        start = 0
        if cursor is not None:
            if not cursor.startswith(f"{learner_id}:") or not cursor.split(":")[1].isdigit():
                raise InvalidCursorError(cursor)
            start = int(cursor.split(":")[1])
        page = mine[start : start + limit]
        more = start + limit < len(mine)
        return PlanPage(
            plans=tuple(
                PlanSummary(p.plan_id, p.subject_id, p.goal, p.status, str(p.created_at))
                for p in page
            ),
            next_cursor=f"{learner_id}:{start + limit}" if more else None,
        )

    def record_progress(self, plan_id: str, learner_id: str, progress: TopicProgress) -> None:
        plan = self.plans.get(plan_id)
        if plan is None or plan.learner_id != learner_id:
            raise PlanNotFoundError(plan_id)
        others = tuple(p for p in plan.progress if p.topic_id != progress.topic_id)
        self.plans[plan_id] = replace(plan, progress=(*others, progress))


class FakeDocumentStore:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.metadata: dict[str, dict[str, Any]] = {}
        self.replaced: list[tuple[str, str]] = []

    def put(self, record: SourceRecord, content: bytes, previous_key: str | None) -> None:
        self.objects[record.document_key] = content
        self.metadata[record.document_key] = document_metadata(record)
        if previous_key and previous_key != record.document_key:
            self.objects.pop(previous_key, None)
            self.metadata.pop(previous_key, None)
            self.replaced.append((record.document_key, previous_key))


class FailingDocumentStore(FakeDocumentStore):
    def put(self, record: SourceRecord, content: bytes, previous_key: str | None) -> None:
        raise OSError("storage unavailable")


class FakeSourceRegistry:
    def __init__(self) -> None:
        self.versions: dict[tuple[str, str, str], SourceRecord] = {}
        self.jobs: dict[str, IngestionJob] = {}

    def add_version(self, record: SourceRecord) -> None:
        key = (record.subject_id, record.source_id, record.version)
        if key in self.versions:
            raise SourceVersionExistsError(record.source_id, record.version)
        self.versions[key] = replace(record, current=False)

    def list_sources(self, subject_id: str) -> list[SourceRecord]:
        return mark_current([r for r in self.versions.values() if r.subject_id == subject_id])

    def record_job(self, job: IngestionJob) -> None:
        self.jobs[job.job_id] = job

    def list_jobs(self) -> list[IngestionJob]:
        return sorted(self.jobs.values(), key=lambda job: job.started_at, reverse=True)


class FakeIngestion:
    def __init__(self) -> None:
        self.next_status: dict[str, IngestionJob] = {}
        self.status_calls = 0

    def start(self) -> IngestionJob:
        return IngestionJob(
            job_id=f"job-{len(self.next_status) + 1}",
            status="STARTING",
            started_at="2026-11-16T10:00:00Z",
            updated_at="2026-11-16T10:00:00Z",
            statistics={},
            failure_reasons=(),
        )

    def get(self, job_id: str) -> IngestionJob:
        self.status_calls += 1
        return self.next_status[job_id]


class FakeRetriever:
    def __init__(self, results: list[RetrievedChunk] | None = None) -> None:
        self.results = results or []
        self.calls: list[tuple[str, str, int]] = []

    def search(self, query: str, subject_id: str, limit: int) -> list[RetrievedChunk]:
        self.calls.append((query, subject_id, limit))
        return self.results[:limit]


class FailingRetriever:
    """A retriever whose backing service is down (for example a Bedrock ClientError)."""

    def search(self, query: str, subject_id: str, limit: int) -> list[RetrievedChunk]:
        raise ConnectionError("knowledge base unreachable")


def chunk(chunk_id: str, title: str = "Runtime", score: float = 0.8) -> RetrievedChunk:
    """A retrieved passage with citation metadata."""
    return RetrievedChunk(
        chunk_id=chunk_id,
        text=f"Text of {chunk_id}.",
        score=score,
        source_id=f"source-{title.lower()}",
        title=title,
        official_url=f"https://docs.example.com/{title.lower()}",
        version="2026-11",
    )


def material_service(
    retriever: Any = None, subjects: list[str] | None = None
) -> CourseMaterialService:
    """A course material service over in-memory fakes: hermetic, never touches disk or AWS."""
    from study_planner_api.curricula import list_curricula

    configured = subjects or [c.subject_id for c in list_curricula()] + ["test-subject"]
    return CourseMaterialService(
        subjects=configured,
        store=FakeDocumentStore(),
        registry=FakeSourceRegistry(),
        ingestion=FakeIngestion(),
        retriever=retriever or FakeRetriever(),
        now=lambda: "2026-11-17T10:00:00.000Z",
    )
