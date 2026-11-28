"""Integration tests for DynamoDB plan persistence."""

import os
from dataclasses import replace
from uuid import uuid4

import boto3
import pytest
from botocore.exceptions import ClientError
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.curricula import get_curriculum
from study_planner_api.domain import AwsUpdate, PlanRequest, StudyPlan
from study_planner_api.dynamodb_repository import DynamoDBPlanRepository
from study_planner_api.explainer import explain_plan
from study_planner_api.fake_explainer import FakePlanExplainer
from study_planner_api.planner import create_plan
from study_planner_api.repository import PlanAlreadyExistsError
from tests.doubles import FakeRetriever, chunk, material_service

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


def make_plan() -> StudyPlan:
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

    assert repository.get(plan.plan_id) == replace(plan, latest_version=1)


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


def test_repository_round_trips_agent_explanations_and_generation_metadata(
    repository: DynamoDBPlanRepository,
) -> None:
    """Agent output and its generation metadata persist atomically with the plan."""
    curriculum = get_curriculum("aws-bedrock-agentcore")
    material = material_service(FakeRetriever([chunk("c1", "Runtime"), chunk("c2", "Gateway")]))
    plan = explain_plan(
        make_plan(), curriculum, FakePlanExplainer(), timeout_seconds=5, material=material
    )
    assert plan.generation is not None and plan.generation.source == "agent"
    assert plan.activities[0].citations[0].chunk_id == "c1"

    repository.create(plan)

    assert repository.get(plan.plan_id) == replace(plan, latest_version=1)


def test_repository_round_trips_a_labelled_baseline_with_null_usage(
    repository: DynamoDBPlanRepository,
) -> None:
    """A fallback plan keeps its reason and records absent token usage as absent."""
    curriculum = get_curriculum("aws-bedrock-agentcore")
    failing = replace(make_plan(), goal="Learn #fail-agent")
    plan = explain_plan(
        failing, curriculum, FakePlanExplainer(), timeout_seconds=5, material=material_service()
    )
    assert plan.generation is not None and plan.generation.fallback_reason == "model_error"

    repository.create(plan)

    assert repository.get(plan.plan_id) == replace(plan, latest_version=1)


def test_the_transactional_write_is_traced_as_an_aws_sdk_span(
    repository: DynamoDBPlanRepository, spans: InMemorySpanExporter
) -> None:
    """Botocore instrumentation records each DynamoDB call in the request's trace (AC-05)."""
    repository.create(make_plan())

    names = [span.name for span in spans.get_finished_spans()]
    assert "DynamoDB.TransactWriteItems" in names


def test_repository_round_trips_recent_aws_updates(repository: DynamoDBPlanRepository) -> None:
    """Updates are copied onto the activity, so a stored plan never changes (Slice 5a)."""
    update = AwsUpdate(
        "upd-111111111111", "AgentCore news", "https://aws.amazon.com/a/", "2026-11-20"
    )
    plan = make_plan()
    first = replace(plan.activities[0], explanation="Why", suggested_minutes=60, updates=(update,))
    plan = replace(plan, activities=(first, *plan.activities[1:]))

    repository.create(plan)

    assert repository.get(plan.plan_id) == replace(plan, latest_version=1)
