"""AWS course material adapters: S3 documents, Knowledge Base ingestion jobs and Retrieve."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Any

from study_planner_api.course_material import (
    DOCUMENT_TYPES,
    IngestionJob,
    RetrievedChunk,
    SourceRecord,
    document_metadata,
)


class S3DocumentStore:
    """Documents and their `.metadata.json` in the documents bucket (admin credentials)."""

    def __init__(self, s3: Any, bucket: str) -> None:
        self._s3 = s3
        self._bucket = bucket

    def put(self, record: SourceRecord, content: bytes, previous_key: str | None) -> None:
        key = record.document_key
        self._s3.put_object(
            Bucket=self._bucket,
            Key=key,
            Body=content,
            ContentType=DOCUMENT_TYPES[PurePosixPath(key).suffix],
        )
        self._s3.put_object(
            Bucket=self._bucket,
            Key=f"{key}.metadata.json",
            Body=json.dumps(document_metadata(record)).encode(),
            ContentType="application/json",
        )
        if previous_key and previous_key != key:
            for stale in (previous_key, f"{previous_key}.metadata.json"):
                self._s3.delete_object(Bucket=self._bucket, Key=stale)


class KnowledgeBaseIngestion:
    """Start and read ingestion jobs of the Knowledge Base's S3 data source (admin credentials)."""

    def __init__(self, agent: Any, knowledge_base_id: str, data_source_id: str) -> None:
        self._agent = agent
        self._ids = {"knowledgeBaseId": knowledge_base_id, "dataSourceId": data_source_id}

    def start(self) -> IngestionJob:
        return _job(self._agent.start_ingestion_job(**self._ids)["ingestionJob"])

    def get(self, job_id: str) -> IngestionJob:
        response = self._agent.get_ingestion_job(**self._ids, ingestionJobId=job_id)
        return _job(response["ingestionJob"])


class KnowledgeBaseRetriever:
    """Retrieve chunks of one subject from the Knowledge Base (app credentials)."""

    def __init__(self, runtime: Any, knowledge_base_id: str) -> None:
        self._runtime = runtime
        self._knowledge_base_id = knowledge_base_id

    def search(self, query: str, subject_id: str, limit: int) -> list[RetrievedChunk]:
        response = self._runtime.retrieve(
            knowledgeBaseId=self._knowledge_base_id,
            retrievalQuery={"text": query},
            retrievalConfiguration={
                "vectorSearchConfiguration": {
                    "numberOfResults": limit,
                    "filter": {"equals": {"key": "subject_id", "value": subject_id}},
                }
            },
        )
        return [_chunk(result) for result in response["retrievalResults"]]


def _chunk(result: dict[str, Any]) -> RetrievedChunk:
    metadata = result.get("metadata", {})
    text = result["content"]["text"]
    chunk_id = (
        metadata.get("x-amz-bedrock-kb-chunk-id")
        or hashlib.sha256(
            f"{result['location']['s3Location']['uri']}\n{text}".encode()
        ).hexdigest()[:16]
    )
    return RetrievedChunk(
        chunk_id=str(chunk_id),
        text=text,
        score=round(float(result["score"]), 4),
        source_id=str(metadata.get("source_id", "")),
        title=str(metadata.get("title", "Untitled source")),
        official_url=str(metadata.get("official_url", "")),
        version=str(metadata.get("version", "")),
    )


def _job(job: dict[str, Any]) -> IngestionJob:
    statistics = job.get("statistics", {})
    return IngestionJob(
        job_id=job["ingestionJobId"],
        status=job["status"],
        started_at=_iso(job["startedAt"]),
        updated_at=_iso(job["updatedAt"]),
        statistics={
            "documents_scanned": statistics.get("numberOfDocumentsScanned", 0),
            "documents_indexed": statistics.get("numberOfNewDocumentsIndexed", 0)
            + statistics.get("numberOfModifiedDocumentsIndexed", 0),
            "documents_failed": statistics.get("numberOfDocumentsFailed", 0),
            "documents_deleted": statistics.get("numberOfDocumentsDeleted", 0),
        },
        failure_reasons=tuple(job.get("failureReasons", [])),
    )


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
