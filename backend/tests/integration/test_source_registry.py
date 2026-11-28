"""Source registry contract (AC-04), run against the in-memory double and DynamoDB Local."""

import os
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import boto3
import pytest
from botocore.exceptions import ClientError

from study_planner_api.course_material import (
    IngestionJob,
    SourceRecord,
    SourceVersionExistsError,
)
from study_planner_api.source_registry import DynamoDBSourceRegistry
from tests.doubles import FakeSourceRegistry

ENDPOINT_URL = os.environ.get("DYNAMODB_ENDPOINT_URL", "http://localhost:8001")
TABLE_NAME = "study-planner-slice-03b-test"

RECORD = SourceRecord(
    subject_id="aws-bedrock-agentcore",
    source_id="aaaaaaaaaaaa",
    title="Runtime",
    official_url="https://docs.aws.amazon.com/runtime",
    version="2026-11",
    document_key="aws-bedrock-agentcore/aaaaaaaaaaaa/document.md",
    registered_at="2026-11-16T10:00:00Z",
    current=True,
)

JOB = IngestionJob(
    job_id="JOB1",
    status="IN_PROGRESS",
    started_at="2026-11-16T10:00:00Z",
    updated_at="2026-11-16T10:00:00Z",
    statistics={"documents_scanned": 1},
    failure_reasons=(),
)


@pytest.fixture(scope="module")
def table() -> Iterator[Any]:
    resource = boto3.resource(
        "dynamodb",
        endpoint_url=ENDPOINT_URL,
        region_name="us-east-1",
        aws_access_key_id="local",
        aws_secret_access_key="local",
    )
    try:
        resource.Table(TABLE_NAME).delete()
        resource.Table(TABLE_NAME).wait_until_not_exists()
    except ClientError as error:
        if error.response["Error"]["Code"] != "ResourceNotFoundException":
            raise
    created = resource.create_table(
        TableName=TABLE_NAME,
        KeySchema=[
            {"AttributeName": "PK", "KeyType": "HASH"},
            {"AttributeName": "SK", "KeyType": "RANGE"},
        ],
        AttributeDefinitions=[
            {"AttributeName": "PK", "AttributeType": "S"},
            {"AttributeName": "SK", "AttributeType": "S"},
        ],
        BillingMode="PAY_PER_REQUEST",
    )
    created.wait_until_exists()
    yield created
    created.delete()


@pytest.fixture(params=["fake", "dynamodb"])
def registry(request: pytest.FixtureRequest) -> Any:
    if request.param == "fake":
        return FakeSourceRegistry()
    table = request.getfixturevalue("table")
    with table.batch_writer() as batch:
        for item in table.scan()["Items"]:
            batch.delete_item(Key={"PK": item["PK"], "SK": item["SK"]})
    return DynamoDBSourceRegistry(table)


def test_versions_are_listed_with_the_latest_current(registry: Any) -> None:
    newer = replace(RECORD, version="2026-12", registered_at="2026-11-16T11:00:00Z")
    other = replace(RECORD, source_id="bbbbbbbbbbbb", title="Gateway")
    elsewhere = replace(RECORD, subject_id="azure-ai-foundry", source_id="cccccccccccc")
    for record in (RECORD, newer, other, elsewhere):
        registry.add_version(record)

    sources = registry.list_sources("aws-bedrock-agentcore")

    assert [(s.title, s.version, s.current) for s in sources] == [
        ("Gateway", "2026-11", True),
        ("Runtime", "2026-12", True),
        ("Runtime", "2026-11", False),
    ]
    assert sources[1] == replace(newer, current=True)


def test_the_same_version_cannot_be_recorded_twice(registry: Any) -> None:
    registry.add_version(RECORD)

    with pytest.raises(SourceVersionExistsError):
        registry.add_version(replace(RECORD, title="Changed"))

    assert [s.title for s in registry.list_sources("aws-bedrock-agentcore")] == ["Runtime"]


def test_jobs_are_upserted_and_listed_newest_first(registry: Any) -> None:
    later = replace(JOB, job_id="JOB2", started_at="2026-11-16T11:00:00Z")
    registry.record_job(JOB)
    registry.record_job(later)

    finished = replace(
        JOB,
        status="FAILED",
        statistics={"documents_scanned": 2, "documents_failed": 1},
        failure_reasons=("too large",),
    )
    registry.record_job(finished)

    assert registry.list_jobs() == [later, finished]


def test_unexpected_dynamodb_errors_are_not_hidden() -> None:
    class BrokenTable:
        name = "broken"

        def put_item(self, **_: Any) -> None:
            raise ClientError(
                {"Error": {"Code": "ProvisionedThroughputExceededException", "Message": "slow"}},
                "PutItem",
            )

    with pytest.raises(ClientError):
        DynamoDBSourceRegistry(BrokenTable()).add_version(RECORD)
