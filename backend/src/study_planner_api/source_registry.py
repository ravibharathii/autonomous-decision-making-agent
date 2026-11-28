"""DynamoDB source registry: every version of every approved source, and ingestion jobs.

Items (single table, ADR 0001):
  PK=SUBJECT#<subject>  SK=SOURCE#<source_id>#VERSION#<version>   one per registered version
  PK=INGESTION          SK=JOB#<started_at>#<job_id>               one per ingestion job
"""

from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from study_planner_api.course_material import (
    IngestionJob,
    SourceRecord,
    SourceVersionExistsError,
    mark_current,
)

RECENT_JOBS = 10


class DynamoDBSourceRegistry:
    def __init__(self, table: Any) -> None:
        self._table = table

    def add_version(self, record: SourceRecord) -> None:
        try:
            self._table.put_item(
                Item={
                    "PK": f"SUBJECT#{record.subject_id}",
                    "SK": f"SOURCE#{record.source_id}#VERSION#{record.version}",
                    "entity_type": "SOURCE_VERSION",
                    "subject_id": record.subject_id,
                    "source_id": record.source_id,
                    "title": record.title,
                    "official_url": record.official_url,
                    "version": record.version,
                    "document_key": record.document_key,
                    "registered_at": record.registered_at,
                },
                ConditionExpression="attribute_not_exists(PK)",
            )
        except ClientError as error:
            if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise SourceVersionExistsError(record.source_id, record.version) from error
            raise

    def list_sources(self, subject_id: str) -> list[SourceRecord]:
        response = self._table.query(
            KeyConditionExpression=Key("PK").eq(f"SUBJECT#{subject_id}")
            & Key("SK").begins_with("SOURCE#"),
        )
        return mark_current(
            SourceRecord(
                subject_id=item["subject_id"],
                source_id=item["source_id"],
                title=item["title"],
                official_url=item["official_url"],
                version=item["version"],
                document_key=item["document_key"],
                registered_at=item["registered_at"],
            )
            for item in response["Items"]
        )

    def record_job(self, job: IngestionJob) -> None:
        self._table.put_item(
            Item={
                "PK": "INGESTION",
                "SK": f"JOB#{job.started_at}#{job.job_id}",
                "entity_type": "INGESTION_JOB",
                "job_id": job.job_id,
                "status": job.status,
                "started_at": job.started_at,
                "updated_at": job.updated_at,
                "statistics": job.statistics,
                "failure_reasons": list(job.failure_reasons),
            }
        )

    def list_jobs(self) -> list[IngestionJob]:
        response = self._table.query(
            KeyConditionExpression=Key("PK").eq("INGESTION"),
            ScanIndexForward=False,
            Limit=RECENT_JOBS,
        )
        return [
            IngestionJob(
                job_id=item["job_id"],
                status=item["status"],
                started_at=item["started_at"],
                updated_at=item["updated_at"],
                statistics={name: int(value) for name, value in item["statistics"].items()},
                failure_reasons=tuple(item["failure_reasons"]),
            )
            for item in response["Items"]
        ]
