"""Domain rules for administrator-managed course material (Slice 3b, AC-03/04/05)."""

import re
from dataclasses import replace

import pytest

from study_planner_api.course_material import (
    MAX_DOCUMENT_BYTES,
    CourseMaterialError,
    CourseMaterialService,
    IngestionJob,
    RetrievedChunk,
    SourceUpload,
    SourceVersionExistsError,
    document_metadata,
    source_id_for,
)
from tests.doubles import (
    FailingDocumentStore,
    FakeDocumentStore,
    FakeIngestion,
    FakeRetriever,
    FakeSourceRegistry,
)

SUBJECTS = ("aws-bedrock-agentcore", "azure-ai-foundry")

UPLOAD = SourceUpload(
    subject_id="aws-bedrock-agentcore",
    title="AgentCore Runtime overview",
    official_url="https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agents-tools-runtime.html",
    version="2026-11",
    filename="runtime.md",
    content=b"# Runtime\nAgentCore Runtime hosts agents.",
)


def service(
    store: FakeDocumentStore | None = None,
    registry: FakeSourceRegistry | None = None,
    ingestion: FakeIngestion | None = None,
    retriever: FakeRetriever | None = None,
    clock: list[str] | None = None,
) -> CourseMaterialService:
    times = iter(clock or [f"2026-11-16T10:00:{second:02d}Z" for second in range(60)])
    return CourseMaterialService(
        subjects=SUBJECTS,
        store=store or FakeDocumentStore(),
        registry=registry or FakeSourceRegistry(),
        ingestion=ingestion or FakeIngestion(),
        retriever=retriever or FakeRetriever(),
        now=lambda: next(times),
    )


def test_source_id_is_stable_for_the_same_official_url() -> None:
    assert source_id_for(UPLOAD.official_url) == source_id_for(UPLOAD.official_url)
    assert source_id_for(UPLOAD.official_url) != source_id_for("https://example.com/other")
    assert len(source_id_for(UPLOAD.official_url)) == 12


def test_registering_a_source_stores_the_document_then_records_it() -> None:
    store, registry = FakeDocumentStore(), FakeSourceRegistry()

    record = service(store, registry).register_source(UPLOAD)

    source_id = source_id_for(UPLOAD.official_url)
    assert record.source_id == source_id
    assert record.document_key == f"aws-bedrock-agentcore/{source_id}/document.md"
    assert record.registered_at == "2026-11-16T10:00:00Z"
    assert record.current is True
    assert store.objects[record.document_key] == UPLOAD.content
    assert store.metadata[record.document_key] == document_metadata(record)
    assert registry.list_sources("aws-bedrock-agentcore") == [record]


def test_document_metadata_carries_the_citation_fields() -> None:
    record = service().register_source(UPLOAD)

    assert document_metadata(record) == {
        "metadataAttributes": {
            "subject_id": "aws-bedrock-agentcore",
            "source_id": record.source_id,
            "title": UPLOAD.title,
            "official_url": UPLOAD.official_url,
            "version": "2026-11",
        }
    }


def test_a_new_version_keeps_the_old_record_and_becomes_current() -> None:
    store, registry = FakeDocumentStore(), FakeSourceRegistry()
    material = service(store, registry)
    first = material.register_source(UPLOAD)

    second = material.register_source(
        replace(UPLOAD, version="2026-12", filename="runtime.pdf", content=b"%PDF-1.7")
    )

    sources = material.list_sources("aws-bedrock-agentcore")
    assert [(item.version, item.current) for item in sources] == [
        ("2026-12", True),
        ("2026-11", False),
    ]
    assert second.document_key.endswith("/document.pdf")
    assert first.document_key not in store.objects
    assert store.replaced == [(second.document_key, first.document_key)]


def test_registering_the_same_version_twice_is_rejected_before_storing() -> None:
    store = FakeDocumentStore()
    material = service(store)
    material.register_source(UPLOAD)
    store.objects.clear()

    with pytest.raises(SourceVersionExistsError):
        material.register_source(UPLOAD)

    assert store.objects == {}


def test_nothing_is_recorded_when_the_document_store_fails() -> None:
    registry = FakeSourceRegistry()

    with pytest.raises(OSError):
        service(FailingDocumentStore(), registry).register_source(UPLOAD)

    assert registry.list_sources("aws-bedrock-agentcore") == []


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"subject_id": "unknown"}, "Subject 'unknown' is not configured"),
        ({"filename": "notes.docx"}, "Only Markdown (.md), text (.txt) or PDF (.pdf) files"),
        ({"filename": "noextension"}, "Only Markdown (.md), text (.txt) or PDF (.pdf) files"),
        ({"content": b""}, "The document is empty"),
        ({"content": b"x" * (MAX_DOCUMENT_BYTES + 1)}, "The document is larger than 2 MB"),
        ({"official_url": "http://docs.aws.amazon.com/x"}, "The official URL must use https"),
        ({"official_url": "https://"}, "The official URL must use https"),
        ({"official_url": "https://example.com/" + "a" * 500}, "at most 500 characters"),
        ({"title": "  "}, "The title is required"),
        ({"title": "t" * 201}, "at most 200 characters"),
        ({"version": ""}, "The version must be 1 to 40 letters, digits"),
        ({"version": "v1/../x"}, "The version must be 1 to 40 letters, digits"),
    ],
)
def test_invalid_uploads_are_rejected_and_nothing_is_stored(
    change: dict[str, object], message: str
) -> None:
    store, registry = FakeDocumentStore(), FakeSourceRegistry()

    with pytest.raises(CourseMaterialError, match=re.escape(message)):
        service(store, registry).register_source(replace(UPLOAD, **change))  # type: ignore[arg-type]

    assert store.objects == {}
    assert registry.versions == {}


def test_titles_are_trimmed() -> None:
    record = service().register_source(replace(UPLOAD, title="  Runtime  "))

    assert record.title == "Runtime"


def test_starting_an_ingestion_records_the_job() -> None:
    registry, ingestion = FakeSourceRegistry(), FakeIngestion()

    job = service(registry=registry, ingestion=ingestion).start_ingestion()

    assert job.status == "STARTING"
    assert registry.list_jobs() == [job]


def test_listing_jobs_refreshes_unfinished_ones_until_they_finish() -> None:
    registry, ingestion = FakeSourceRegistry(), FakeIngestion()
    material = service(registry=registry, ingestion=ingestion)
    started = material.start_ingestion()
    finished = IngestionJob(
        job_id=started.job_id,
        status="COMPLETE",
        started_at=started.started_at,
        updated_at="2026-11-16T10:05:00Z",
        statistics={"documents_scanned": 3, "documents_indexed": 3, "documents_failed": 0},
        failure_reasons=(),
    )
    ingestion.next_status[started.job_id] = finished

    assert material.list_jobs() == [finished]
    assert registry.list_jobs() == [finished]
    assert material.list_jobs() == [finished]
    assert ingestion.status_calls == 1


def test_search_returns_the_retriever_results_for_the_subject() -> None:
    chunk = RetrievedChunk(
        chunk_id="c1",
        text="AgentCore Runtime hosts agents.",
        score=0.82,
        source_id="abc",
        title="Runtime",
        official_url="https://docs.aws.amazon.com/x",
        version="2026-11",
    )
    retriever = FakeRetriever([chunk])

    results = service(retriever=retriever).search("aws-bedrock-agentcore", " runtime ", 3)

    assert results == [chunk]
    assert retriever.calls == [("runtime", "aws-bedrock-agentcore", 3)]


@pytest.mark.parametrize(
    ("subject_id", "query", "limit", "message"),
    [
        ("unknown", "runtime", 3, "Subject 'unknown' is not configured"),
        ("aws-bedrock-agentcore", "  ", 3, "The query is required"),
        ("aws-bedrock-agentcore", "q" * 501, 3, "at most 500 characters"),
        ("aws-bedrock-agentcore", "runtime", 0, "between 1 and 10"),
        ("aws-bedrock-agentcore", "runtime", 11, "between 1 and 10"),
    ],
)
def test_invalid_searches_are_rejected(
    subject_id: str, query: str, limit: int, message: str
) -> None:
    retriever = FakeRetriever()

    with pytest.raises(CourseMaterialError, match=message):
        service(retriever=retriever).search(subject_id, query, limit)

    assert retriever.calls == []


def test_listing_sources_of_an_unknown_subject_is_rejected() -> None:
    with pytest.raises(CourseMaterialError, match="not configured"):
        service().list_sources("unknown")
