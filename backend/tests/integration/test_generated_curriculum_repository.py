"""Slice 5e: a generated curriculum is stored once in META and read with every version, against
DynamoDB Local (AC-04)."""

import os
from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from uuid import uuid4

import boto3
import pytest

from study_planner_api.curricula import AWS_BEDROCK_AGENTCORE, curriculum_for
from study_planner_api.domain import Curriculum, GeneratedCurriculum, PlanRequest, Topic
from study_planner_api.dynamodb_repository import DynamoDBPlanRepository
from study_planner_api.planner import create_plan
from study_planner_api.table_schema import table_definition

ENDPOINT_URL = os.environ.get("DYNAMODB_ENDPOINT_URL", "http://localhost:8001")
TABLE_NAME = "study-planner-slice-05e-test"
GENERATED = GeneratedCurriculum(
    subject_name="Kubernetes operators",
    topics=(
        Topic("kubernetes-basics", title="Kubernetes basics"),
        Topic("custom-resources", ("kubernetes-basics",), "Custom resources"),
        Topic("operator-testing", ("custom-resources",), "Operator testing"),
    ),
    generator_model="deepseek.v3.2",
    provider="bedrock",
    method="native",
    attempts=2,
    latency_ms=2100,
    input_tokens=1210,
    output_tokens=950,
    cost_micro_usd=1834,
    price_as_of="2026-11-22T00:00:00Z",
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


def test_the_generated_curriculum_round_trips_with_every_version(
    repository: DynamoDBPlanRepository, table: Any
) -> None:
    subject_id = f"generated-{uuid4()}"
    curriculum = Curriculum(subject_id, GENERATED.subject_name, GENERATED.topics)
    plan = create_plan(
        PlanRequest(subject_id, "Test operators", 120, 4), curriculum, str(uuid4()), "c"
    )
    plan = replace(plan, learner_id="l1", created_at="t1", curriculum=GENERATED)
    repository.create(plan)
    second = replace(plan, version=2, correlation_id="c2", created_at="t2", curriculum=None)
    repository.create_version(second, 1)

    for read in (repository.get(plan.plan_id), repository.get_version(plan.plan_id, 1)):
        assert read is not None and read.curriculum == GENERATED
        assert curriculum_for(read).topics == GENERATED.topics
    assert repository.get_version(plan.plan_id, 2).curriculum == GENERATED  # type: ignore[union-attr]
    stored = table.get_item(Key={"PK": f"PLAN#{plan.plan_id}", "SK": "META"})["Item"]
    assert stored["curriculum"]["source"] == "generated"
    assert stored["curriculum"]["topics"][1] == {
        "topic_id": "custom-resources",
        "title": "Custom resources",
        "prerequisites": ["kubernetes-basics"],
    }


def test_a_curated_plan_stores_no_curriculum(
    repository: DynamoDBPlanRepository, table: Any
) -> None:
    plan = create_plan(
        PlanRequest("aws-bedrock-agentcore", "Gateway", 120, 4),
        AWS_BEDROCK_AGENTCORE,
        str(uuid4()),
        "c",
    )
    repository.create(replace(plan, learner_id="l1", created_at="t1"))

    read = repository.get(plan.plan_id)
    assert read is not None and read.curriculum is None
    stored = table.get_item(Key={"PK": f"PLAN#{plan.plan_id}", "SK": "META"})["Item"]
    assert "curriculum" not in stored
