"""Slice 5f: resources per topic and the daily YouTube count, against DynamoDB Local (AC-05,
AC-06)."""

import os
from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from uuid import uuid4

import boto3
import pytest

from study_planner_api.curricula import AWS_BEDROCK_AGENTCORE
from study_planner_api.domain import PlanRequest, ResourcePick, TopicResources
from study_planner_api.dynamodb_repository import DynamoDBPlanRepository, DynamoDBQuota
from study_planner_api.planner import create_plan
from study_planner_api.repository import PlanNotFoundError
from study_planner_api.table_schema import table_definition

ENDPOINT_URL = os.environ.get("DYNAMODB_ENDPOINT_URL", "http://localhost:8001")
TABLE_NAME = "study-planner-slice-05f-test"
FOUND = TopicResources(
    topic_id="agent-fundamentals",
    picks=(
        ResourcePick(
            "video",
            "abcdefghijk",
            "Agents explained",
            "KubeTube",
            "https://www.youtube.com/watch?v=abcdefghijk",
            "A clear intro.",
        ),
    ),
    source="agent",
    method="native",
    provider="bedrock",
    model_id="deepseek.v3.2",
    found_at="2026-11-22T10:00:00Z",
    missing=("book",),
    videos="ok",
    input_tokens=1500,
    output_tokens=300,
    cost_micro_usd=1485,
    price_as_of="2026-11-22",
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


def stored_plan(repository: DynamoDBPlanRepository) -> Any:
    plan = create_plan(
        PlanRequest("aws-bedrock-agentcore", "Runtime", 120, 4),
        AWS_BEDROCK_AGENTCORE,
        str(uuid4()),
        "c",
        focus_topic_id="agentcore-runtime",
    )
    plan = replace(plan, learner_id="l1", created_at="t1")
    repository.create(plan)
    return plan


def test_resources_round_trip_and_are_read_with_every_version(
    repository: DynamoDBPlanRepository,
) -> None:
    plan = stored_plan(repository)
    repository.put_resources(plan.plan_id, "l1", FOUND)
    repository.create_version(replace(plan, version=2, correlation_id="c2", created_at="t2"), 1)

    latest = repository.get(plan.plan_id)
    first = repository.get_version(plan.plan_id, 1)

    assert latest is not None and latest.resources == (FOUND,)
    assert first is not None and first.resources == (FOUND,)
    assert len(latest.activities) == 5  # resources are not activities


def test_finding_again_replaces_the_topic_s_resources(repository: DynamoDBPlanRepository) -> None:
    plan = stored_plan(repository)
    repository.put_resources(plan.plan_id, "l1", FOUND)
    repository.put_resources(plan.plan_id, "l1", replace(FOUND, picks=(), source="fallback"))

    read = repository.get(plan.plan_id)

    assert read is not None and [r.source for r in read.resources] == ["fallback"]


def test_only_the_owner_can_store_resources(repository: DynamoDBPlanRepository) -> None:
    plan = stored_plan(repository)

    with pytest.raises(PlanNotFoundError):
        repository.put_resources(plan.plan_id, "someone-else", FOUND)


def test_the_daily_youtube_count_stops_at_the_limit(table: Any) -> None:
    day = f"2026-11-{uuid4().hex[:6]}"
    quota = DynamoDBQuota(table, limit=2, today=lambda: day)

    assert [quota.take(), quota.take(), quota.take()] == [True, True, False]
    item = table.get_item(Key={"PK": "QUOTA#youtube", "SK": day})["Item"]
    assert int(item["searches"]) == 2
    assert DynamoDBQuota(table, limit=2, today=lambda: day + "-next").take()
