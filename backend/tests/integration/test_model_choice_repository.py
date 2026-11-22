"""Slice 5c: a plan stores its model and each version its cost, against DynamoDB Local
(AC-05, AC-06)."""

import os
from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from uuid import uuid4

import boto3
import pytest

from study_planner_api.curricula import AWS_BEDROCK_AGENTCORE
from study_planner_api.domain import GenerationMetadata, PlanRequest
from study_planner_api.dynamodb_repository import DynamoDBPlanRepository
from study_planner_api.planner import create_plan
from study_planner_api.table_schema import table_definition

ENDPOINT_URL = os.environ.get("DYNAMODB_ENDPOINT_URL", "http://localhost:8001")
TABLE_NAME = "study-planner-slice-05c-test"


@pytest.fixture(scope="module")
def table() -> Iterator[Any]:
    resource = boto3.resource(
        "dynamodb",
        endpoint_url=ENDPOINT_URL,
        region_name="us-east-1",
        aws_access_key_id="local",
        aws_secret_access_key="local",
    )
    if TABLE_NAME in [t.name for t in resource.tables.all()]:
        resource.Table(TABLE_NAME).delete()
        resource.Table(TABLE_NAME).wait_until_not_exists()
    created = resource.create_table(**table_definition(TABLE_NAME))
    created.wait_until_exists()
    yield created
    created.delete()


@pytest.fixture
def repository(table: Any) -> DynamoDBPlanRepository:
    return DynamoDBPlanRepository(table)


GENERATION = GenerationMetadata(
    "agent",
    "bedrock",
    "deepseek.v3.2",
    "plan_explainer_v5",
    900,
    7700,
    1000,
    cost_micro_usd=6624,
    price_as_of="2026-11-22",
)


def test_the_plan_s_model_and_cost_round_trip(repository: DynamoDBPlanRepository) -> None:
    plan = create_plan(
        PlanRequest("aws-bedrock-agentcore", "Ship", 120, 4),
        AWS_BEDROCK_AGENTCORE,
        str(uuid4()),
        "corr",
    )
    plan = replace(
        plan,
        learner_id="l1",
        created_at="2026-11-22T10:00:00.000Z",
        model_id="deepseek.v3.2",
        generation=GENERATION,
    )
    repository.create(plan)
    revised = replace(
        plan,
        version=2,
        correlation_id="corr-2",
        created_at="2026-11-22T11:00:00.000Z",
        generation=replace(GENERATION, cost_micro_usd=5000),
    )
    repository.create_version(revised, 1)

    stored = repository.get(plan.plan_id)
    first = repository.get_version(plan.plan_id, 1)

    assert stored is not None and first is not None
    assert (stored.model_id, first.model_id) == ("deepseek.v3.2", "deepseek.v3.2")
    assert first.generation == GENERATION
    assert stored.generation is not None and stored.generation.cost_micro_usd == 5000


def test_a_plan_from_before_model_choice_has_no_model_or_cost(
    repository: DynamoDBPlanRepository,
) -> None:
    plan = create_plan(
        PlanRequest("aws-bedrock-agentcore", "Ship", 120, 4),
        AWS_BEDROCK_AGENTCORE,
        str(uuid4()),
        "corr",
    )
    old = replace(GENERATION, cost_micro_usd=None, price_as_of=None)
    repository.create(replace(plan, learner_id="l1", created_at="t", generation=old))

    stored = repository.get(plan.plan_id)

    assert stored is not None and stored.model_id is None
    assert stored.generation is not None and stored.generation.cost_micro_usd is None
