"""Admin API contract: token, uploads, versions, ingestion, search and traces (AC-03 to AC-06)."""

import itertools
from collections.abc import Iterator
from typing import Any

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.course_material import (
    MAX_DOCUMENT_BYTES,
    CourseMaterialService,
    IngestionJob,
    RetrievedChunk,
)
from study_planner_api.curricula import list_curricula
from study_planner_api.main import AdminConfigurationError, create_app
from tests.doubles import FakeDocumentStore, FakeIngestion, FakeRetriever, FakeSourceRegistry

TOKEN = "a-very-long-admin-token-for-tests-0123456789"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
SUBJECT = "aws-bedrock-agentcore"
FORM = {
    "title": "AgentCore Runtime overview",
    "official_url": "https://docs.aws.amazon.com/bedrock-agentcore/runtime.html",
    "version": "2026-11",
}
CHUNK = RetrievedChunk(
    chunk_id="chunk-1",
    text="AgentCore Runtime hosts agents.",
    score=0.8,
    source_id="abc",
    title="Runtime",
    official_url="https://docs.aws.amazon.com/runtime",
    version="2026-11",
)


class Parts:
    def __init__(self) -> None:
        self.seconds = itertools.count()
        self.store = FakeDocumentStore()
        self.registry = FakeSourceRegistry()
        self.ingestion = FakeIngestion()
        self.retriever = FakeRetriever([CHUNK])
        self.service = CourseMaterialService(
            subjects=[c.subject_id for c in list_curricula()],
            store=self.store,
            registry=self.registry,
            ingestion=self.ingestion,
            retriever=self.retriever,
            now=lambda: f"2026-11-16T10:00:{next(self.seconds):02d}.000Z",
        )


@pytest.fixture
def parts() -> Parts:
    return Parts()


@pytest.fixture
def admin(parts: Parts, repository: Any, tracer_provider: TracerProvider) -> Iterator[TestClient]:
    app = create_app(
        repository,
        tracer_provider=tracer_provider,
        course_material=parts.service,
        admin_token=TOKEN,
    )
    with TestClient(app) as test_client:
        yield test_client


def upload(
    client: TestClient,
    headers: dict[str, str] | None = AUTH,
    filename: str = "runtime.md",
    content: bytes = b"# Runtime\nAgentCore Runtime hosts agents.",
    subject: str = SUBJECT,
    **form: str,
) -> Any:
    return client.post(
        f"/admin/subjects/{subject}/sources",
        headers=headers,
        data={**FORM, **form},
        files={"file": (filename, content, "text/markdown")},
    )


@pytest.mark.parametrize(
    "headers",
    [None, {"Authorization": "Bearer wrong-token"}, {"Authorization": TOKEN}],
)
def test_admin_calls_without_the_token_are_refused_and_change_nothing(
    admin: TestClient, parts: Parts, headers: dict[str, str] | None
) -> None:
    responses = [
        upload(admin, headers=headers),
        admin.get(f"/admin/subjects/{SUBJECT}/sources", headers=headers),
        admin.post("/admin/ingestions", headers=headers),
        admin.get("/admin/ingestions", headers=headers),
        admin.post(f"/admin/subjects/{SUBJECT}/search", headers=headers, json={"query": "runtime"}),
    ]

    assert [response.status_code for response in responses] == [401] * 5
    assert responses[0].json() == {"detail": "Admin token required"}
    assert parts.store.objects == {}
    assert parts.registry.jobs == {}
    assert parts.retriever.calls == []


def test_admin_is_disabled_without_a_configured_token(parts: Parts, repository: Any) -> None:
    app = create_app(
        repository, tracer_provider=None, course_material=parts.service, admin_token=None
    )
    with TestClient(app) as client:
        response = client.get(f"/admin/subjects/{SUBJECT}/sources", headers=AUTH)

    assert response.status_code == 503
    assert response.json() == {"detail": "Admin is disabled: set ADMIN_TOKEN (see .env.admin)"}


def test_a_short_admin_token_stops_startup(repository: Any) -> None:
    with pytest.raises(AdminConfigurationError, match="at least 24 characters"):
        create_app(repository, tracer_provider=None, admin_token="short")


def test_admin_token_is_read_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, parts: Parts, repository: Any
) -> None:
    monkeypatch.setenv("ADMIN_TOKEN", TOKEN)
    app = create_app(repository, tracer_provider=None, course_material=parts.service)
    with TestClient(app) as client:
        assert client.get(f"/admin/subjects/{SUBJECT}/sources", headers=AUTH).status_code == 200


def test_uploading_a_source_registers_its_first_version(admin: TestClient, parts: Parts) -> None:
    response = upload(admin)

    assert response.status_code == 201
    body = response.json()
    assert body == {
        "source_id": body["source_id"],
        "title": FORM["title"],
        "official_url": FORM["official_url"],
        "version": "2026-11",
        "registered_at": "2026-11-16T10:00:00.000Z",
        "current": True,
    }
    assert list(parts.store.objects.values()) == [b"# Runtime\nAgentCore Runtime hosts agents."]


def test_sources_are_listed_with_versions_and_the_current_one(admin: TestClient) -> None:
    upload(admin)
    upload(admin, version="2026-12")

    response = admin.get(f"/admin/subjects/{SUBJECT}/sources", headers=AUTH)

    assert response.status_code == 200
    assert [(s["version"], s["current"]) for s in response.json()] == [
        ("2026-12", True),
        ("2026-11", False),
    ]


def test_registering_the_same_version_again_is_a_conflict(admin: TestClient) -> None:
    upload(admin)

    response = upload(admin)

    assert response.status_code == 409
    assert "already registered" in response.json()["detail"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"filename": "notes.docx"}, "Only Markdown (.md), text (.txt) or PDF (.pdf)"),
        ({"content": b"x" * (MAX_DOCUMENT_BYTES + 1)}, "larger than 2 MB"),
        ({"subject": "unknown"}, "Subject 'unknown' is not configured"),
        ({"official_url": "http://docs.aws.amazon.com/x"}, "must use https"),
        ({"version": "../x"}, "The version must be"),
        ({"title": " "}, "The title is required"),
    ],
)
def test_invalid_uploads_are_rejected_with_a_clear_message(
    admin: TestClient, parts: Parts, change: dict[str, Any], message: str
) -> None:
    response = upload(admin, **change)

    assert response.status_code == 400
    assert message in response.json()["detail"]
    assert parts.store.objects == {}


def test_ingestion_is_started_and_its_status_listed(admin: TestClient, parts: Parts) -> None:
    started = admin.post("/admin/ingestions", headers=AUTH)

    assert started.status_code == 202
    job = started.json()
    assert job["status"] == "STARTING"
    parts.ingestion.next_status[job["job_id"]] = IngestionJob(
        job_id=job["job_id"],
        status="COMPLETE",
        started_at=job["started_at"],
        updated_at="2026-11-16T10:05:00Z",
        statistics={"documents_scanned": 1, "documents_indexed": 1, "documents_failed": 0},
        failure_reasons=(),
    )

    listed = admin.get("/admin/ingestions", headers=AUTH)

    assert listed.status_code == 200
    assert listed.json() == [
        {
            "job_id": job["job_id"],
            "status": "COMPLETE",
            "started_at": job["started_at"],
            "updated_at": "2026-11-16T10:05:00Z",
            "statistics": {"documents_scanned": 1, "documents_indexed": 1, "documents_failed": 0},
            "failure_reasons": [],
        }
    ]


def test_test_search_returns_ranked_chunks_with_sources(admin: TestClient, parts: Parts) -> None:
    response = admin.post(
        f"/admin/subjects/{SUBJECT}/search", headers=AUTH, json={"query": "runtime", "limit": 3}
    )

    assert response.status_code == 200
    assert response.json() == [
        {
            "chunk_id": "chunk-1",
            "text": "AgentCore Runtime hosts agents.",
            "score": 0.8,
            "source_id": "abc",
            "title": "Runtime",
            "official_url": "https://docs.aws.amazon.com/runtime",
            "version": "2026-11",
        }
    ]
    assert parts.retriever.calls == [("runtime", SUBJECT, 3)]


def test_invalid_search_is_rejected(admin: TestClient) -> None:
    response = admin.post(
        f"/admin/subjects/{SUBJECT}/search", headers=AUTH, json={"query": "runtime", "limit": 50}
    )

    assert response.status_code == 400
    assert "between 1 and 10" in response.json()["detail"]


def test_aws_failures_are_reported_without_details(admin: TestClient, parts: Parts) -> None:
    def denied(query: str, subject_id: str, limit: int) -> list[RetrievedChunk]:
        raise ClientError(
            {"Error": {"Code": "AccessDeniedException", "Message": "arn:aws:iam::123:role"}},
            "Retrieve",
        )

    parts.retriever.search = denied  # type: ignore[method-assign]

    response = admin.post(f"/admin/subjects/{SUBJECT}/search", headers=AUTH, json={"query": "x"})

    assert response.status_code == 502
    assert response.json() == {
        "detail": "The course material service failed (AccessDeniedException)"
    }


def test_admin_actions_are_traced_without_the_token(
    admin: TestClient, spans: InMemorySpanExporter
) -> None:
    upload(admin)
    admin.post("/admin/ingestions", headers=AUTH)
    admin.post(f"/admin/subjects/{SUBJECT}/search", headers=AUTH, json={"query": "runtime"})

    roots = {
        span.name: dict(span.attributes or {})
        for span in spans.get_finished_spans()
        if span.parent is None
    }
    upload_span = roots["POST /admin/subjects/{subject_id}/sources"]
    assert upload_span["course.subject_id"] == SUBJECT
    assert upload_span["course.version"] == "2026-11"
    assert upload_span["course.document_bytes"] == 41
    assert roots["POST /admin/ingestions"]["ingestion.status"] == "STARTING"
    search_span = roots["POST /admin/subjects/{subject_id}/search"]
    assert search_span["retrieval.query"] == "runtime"
    assert search_span["retrieval.chunk_ids"] == ("chunk-1",)
    assert search_span["retrieval.scores"] == (0.8,)
    everything = repr([dict(span.attributes or {}) for span in spans.get_finished_spans()])
    assert TOKEN not in everything


def test_search_queries_are_dropped_when_content_capture_is_off(
    admin: TestClient, content_off: InMemorySpanExporter
) -> None:
    admin.post(f"/admin/subjects/{SUBJECT}/search", headers=AUTH, json={"query": "runtime"})

    attributes = [dict(span.attributes or {}) for span in content_off.get_finished_spans()]
    assert all("retrieval.query" not in item for item in attributes)
    assert any(item.get("retrieval.chunk_ids") == ("chunk-1",) for item in attributes)


def test_unreachable_aws_is_reported_as_unavailable(admin: TestClient, parts: Parts) -> None:
    def unreachable() -> IngestionJob:
        raise EndpointConnectionError(endpoint_url="https://bedrock-agent.us-east-2.amazonaws.com")

    parts.ingestion.start = unreachable  # type: ignore[method-assign]

    response = admin.post("/admin/ingestions", headers=AUTH)

    assert response.status_code == 502
    assert response.json() == {"detail": "The course material service is unreachable"}


def test_course_material_is_built_from_the_environment_on_first_use(
    monkeypatch: pytest.MonkeyPatch, parts: Parts, repository: Any
) -> None:
    built: list[str] = []

    def factory(env: Any, make_table: Any, make_tools: Any) -> Any:
        def build() -> CourseMaterialService:
            built.append("built")
            return parts.service

        return build

    monkeypatch.setattr("study_planner_api.main.course_material_factory", factory)
    app = create_app(repository, tracer_provider=None, admin_token=TOKEN)
    with TestClient(app) as client:
        assert built == []
        for _ in range(2):
            assert client.get(f"/admin/subjects/{SUBJECT}/sources", headers=AUTH).status_code == 200

    assert built == ["built"]
