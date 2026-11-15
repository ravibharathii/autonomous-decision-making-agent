"""Integration tests for DynamoDB plan persistence."""

import os
from uuid import uuid4

import boto3
import pytest
from botocore.exceptions import ClientError

from study_planner_api.curricula import get_curriculum
from study_planner_api.domain import PlanRequest
from study_planner_api.dynamodb_repository import DynamoDBPlanRepository
from study_planner_api.planner import create_plan
from study_planner_api.repository import PlanAlreadyExistsError

ENDPOINT_URL = os.environ.get("DYNAMODB_ENDPOINT_URL", "http://localhost:8001")
TABLE_NAME = "study-planner-slice-01-test"


@pytest.fixture(scope="module")
def table() -> object:
    """Create an isolated DynamoDB Local table for repository tests."""
    resource = boto3.resource(
        "dynamodb",
        endpoint_url=ENDPOINT_URL,
        region_name="us-east-1",
        aws_access_key_id="local",
        aws_secret_access_key="local",
    )
    try:
        existing = resource.Table(TABLE_NAME)
        existing.delete()
        existing.wait_until_not_exists()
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
    created.wait_until_not_exists()


@pytest.fixture
def repository(table: object) -> DynamoDBPlanRepository:
    """Return the repository connected to the test table."""
    return DynamoDBPlanRepository(table)


def make_plan() -> object:
    """Build one complete plan using the real curriculum."""
    plan_id = str(uuid4())
    return create_plan(
        PlanRequest(
            subject_id="aws-bedrock-agentcore",
            goal="Deploy a working AgentCore agent",
            weekly_minutes=300,
            target_weeks=8,
        ),
        get_curriculum("aws-bedrock-agentcore"),
        plan_id,
        str(uuid4()),
    )


def test_repository_atomically_creates_and_reconstructs_plan(
    repository: DynamoDBPlanRepository,
) -> None:
    """All plan items round-trip as one domain object."""
    plan = make_plan()

    repository.create(plan)

    assert repository.get(plan.plan_id) == plan


def test_repository_prevents_overwriting_plan_version(
    repository: DynamoDBPlanRepository,
) -> None:
    """The plan metadata condition protects an existing version."""
    plan = make_plan()
    repository.create(plan)

    with pytest.raises(PlanAlreadyExistsError):
        repository.create(plan)


def test_repository_returns_none_for_unknown_plan(
    repository: DynamoDBPlanRepository,
) -> None:
    """An unknown partition has no domain representation."""
    assert repository.get(str(uuid4())) is None
