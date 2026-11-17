"""AWS course material adapters, tested against stubbed AWS responses (no calls, no cost)."""

import json
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import boto3
import pytest
from botocore.stub import Stubber

from study_planner_api.aws_course_material import (
    KnowledgeBaseIngestion,
    KnowledgeBaseRetriever,
    S3DocumentStore,
)
from study_planner_api.course_material import IngestionJob, RetrievedChunk, SourceRecord

RECORD = SourceRecord(
    subject_id="aws-bedrock-agentcore",
    source_id="aaaaaaaaaaaa",
    title="Runtime",
    official_url="https://docs.aws.amazon.com/runtime",
    version="2026-11",
    document_key="aws-bedrock-agentcore/aaaaaaaaaaaa/document.pdf",
    registered_at="2026-11-16T10:00:00Z",
    current=True,
)


def client(service: str) -> Any:
    return boto3.client(
        service,
        region_name="us-east-2",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )


@pytest.fixture
def s3() -> Iterator[tuple[Any, Stubber]]:
    s3_client = client("s3")
    with Stubber(s3_client) as stubber:
        yield s3_client, stubber
        stubber.assert_no_pending_responses()


def test_s3_store_writes_document_and_metadata(s3: tuple[Any, Stubber]) -> None:
    s3_client, stubber = s3
    stubber.add_response(
        "put_object",
        {},
        {
            "Bucket": "docs",
            "Key": RECORD.document_key,
            "Body": b"%PDF",
            "ContentType": "application/pdf",
        },
    )
    stubber.add_response(
        "put_object",
        {},
        {
            "Bucket": "docs",
            "Key": f"{RECORD.document_key}.metadata.json",
            "Body": json.dumps(
                {
                    "metadataAttributes": {
                        "subject_id": "aws-bedrock-agentcore",
                        "source_id": "aaaaaaaaaaaa",
                        "title": "Runtime",
                        "official_url": "https://docs.aws.amazon.com/runtime",
                        "version": "2026-11",
                    }
                }
            ).encode(),
            "ContentType": "application/json",
        },
    )

    S3DocumentStore(s3_client, "docs").put(RECORD, b"%PDF", RECORD.document_key)


def test_s3_store_deletes_the_previous_files_when_the_key_changes(
    s3: tuple[Any, Stubber],
) -> None:
    s3_client, stubber = s3
    previous = "aws-bedrock-agentcore/aaaaaaaaaaaa/document.md"
    for _ in range(2):
        stubber.add_response("put_object", {})
    for key in (previous, f"{previous}.metadata.json"):
        stubber.add_response("delete_object", {}, {"Bucket": "docs", "Key": key})

    S3DocumentStore(s3_client, "docs").put(RECORD, b"%PDF", previous)


def job_response(status: str, **statistics: int) -> dict[str, Any]:
    return {
        "ingestionJob": {
            "knowledgeBaseId": "KB12345678",
            "dataSourceId": "DS12345678",
            "ingestionJobId": "JOB1234567",
            "status": status,
            "statistics": statistics,
            "failureReasons": ["one document was too large"] if status == "FAILED" else [],
            "startedAt": datetime(2026, 11, 16, 10, 0, tzinfo=UTC),
            "updatedAt": datetime(2026, 11, 16, 10, 5, tzinfo=UTC),
        }
    }


def test_ingestion_starts_a_job_for_the_knowledge_base_data_source() -> None:
    agent = client("bedrock-agent")
    with Stubber(agent) as stubber:
        stubber.add_response(
            "start_ingestion_job",
            job_response("STARTING"),
            {"knowledgeBaseId": "KB12345678", "dataSourceId": "DS12345678"},
        )

        job = KnowledgeBaseIngestion(agent, "KB12345678", "DS12345678").start()

    assert job == IngestionJob(
        job_id="JOB1234567",
        status="STARTING",
        started_at="2026-11-16T10:00:00Z",
        updated_at="2026-11-16T10:05:00Z",
        statistics={
            "documents_scanned": 0,
            "documents_indexed": 0,
            "documents_failed": 0,
            "documents_deleted": 0,
        },
        failure_reasons=(),
    )


def test_ingestion_status_maps_bedrock_statistics() -> None:
    agent = client("bedrock-agent")
    with Stubber(agent) as stubber:
        stubber.add_response(
            "get_ingestion_job",
            job_response(
                "FAILED",
                numberOfDocumentsScanned=4,
                numberOfNewDocumentsIndexed=2,
                numberOfModifiedDocumentsIndexed=1,
                numberOfDocumentsFailed=1,
                numberOfDocumentsDeleted=1,
            ),
            {
                "knowledgeBaseId": "KB12345678",
                "dataSourceId": "DS12345678",
                "ingestionJobId": "JOB1234567",
            },
        )

        job = KnowledgeBaseIngestion(agent, "KB12345678", "DS12345678").get("JOB1234567")

    assert job.status == "FAILED"
    assert job.statistics == {
        "documents_scanned": 4,
        "documents_indexed": 3,
        "documents_failed": 1,
        "documents_deleted": 1,
    }
    assert job.failure_reasons == ("one document was too large",)


def test_retriever_filters_by_subject_and_maps_citation_fields() -> None:
    runtime = client("bedrock-agent-runtime")
    with Stubber(runtime) as stubber:
        stubber.add_response(
            "retrieve",
            {
                "retrievalResults": [
                    {
                        "content": {"type": "TEXT", "text": "AgentCore Runtime hosts agents."},
                        "location": {
                            "type": "S3",
                            "s3Location": {"uri": "s3://docs/aws/aaaaaaaaaaaa/document.pdf"},
                        },
                        "score": 0.61234567,
                        "metadata": {
                            "x-amz-bedrock-kb-chunk-id": "chunk-1",
                            "subject_id": "aws-bedrock-agentcore",
                            "source_id": "aaaaaaaaaaaa",
                            "title": "Runtime",
                            "official_url": "https://docs.aws.amazon.com/runtime",
                            "version": "2026-11",
                        },
                    },
                    {
                        "content": {"type": "TEXT", "text": "Second chunk."},
                        "location": {"type": "S3", "s3Location": {"uri": "s3://docs/x"}},
                        "score": 0.4,
                        "metadata": {"version": 3},
                    },
                ]
            },
            {
                "knowledgeBaseId": "KB12345678",
                "retrievalQuery": {"text": "runtime"},
                "retrievalConfiguration": {
                    "vectorSearchConfiguration": {
                        "numberOfResults": 2,
                        "filter": {
                            "equals": {"key": "subject_id", "value": "aws-bedrock-agentcore"}
                        },
                    }
                },
            },
        )

        results = KnowledgeBaseRetriever(runtime, "KB12345678").search(
            "runtime", "aws-bedrock-agentcore", 2
        )

    assert results[0] == RetrievedChunk(
        chunk_id="chunk-1",
        text="AgentCore Runtime hosts agents.",
        score=0.6123,
        source_id="aaaaaaaaaaaa",
        title="Runtime",
        official_url="https://docs.aws.amazon.com/runtime",
        version="2026-11",
    )
    second = results[1]
    assert len(second.chunk_id) == 16
    assert (second.source_id, second.title, second.official_url, second.version) == (
        "",
        "Untitled source",
        "",
        "3",
    )
