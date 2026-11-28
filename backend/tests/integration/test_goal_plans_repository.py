"""Slice 5d: each version stores its topics and focus, against DynamoDB Local (AC-04)."""

import os
from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from uuid import uuid4

import boto3
import pytest

from study_planner_api.curricula import AWS_BEDROCK_AGENTCORE
from study_planner_api.domain import FocusMetadata, PlanRequest, WhatChanged
from study_planner_api.dynamodb_repository import DynamoDBPlanRepository
from study_planner_api.planner import create_plan
from study_planner_api.table_schema import table_definition

ENDPOINT_URL = os.environ.get("DYNAMODB_ENDPOINT_URL", "http://localhost:8001")
TABLE_NAME = "study-planner-slice-05d-test"
FOCUS = FocusMetadata(
    "agentcore-gateway",
    "Your goal is Gateway.",
    "agent",
    "native",
    "bedrock",
    "deepseek.v3.2",
    1200,
    None,
    640,
    38,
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


def test_topics_and_focus_round_trip_per_version(repository: DynamoDBPlanRepository) -> None:
    plan = create_plan(
        PlanRequest("aws-bedrock-agentcore", "Gateway", 120, 4),
        AWS_BEDROCK_AGENTCORE,
        str(uuid4()),
        "c",
        focus_topic_id="agentcore-gateway",
    )
    plan = replace(plan, learner_id="l1", created_at="t1", focus=FOCUS)
    repository.create(plan)
    memory = create_plan(
        PlanRequest("aws-bedrock-agentcore", "Memory", 120, 4),
        AWS_BEDROCK_AGENTCORE,
        plan.plan_id,
        "c2",
        focus_topic_id="agentcore-memory",
    )
    revised = replace(
        memory,
        version=2,
        learner_id="l1",
        created_at="t2",
        focus=replace(FOCUS, topic_id="agentcore-memory", method="strands"),
        what_changed=WhatChanged((), (), (), ("agentcore-memory",), ("tools-and-mcp",)),
    )
    repository.create_version(revised, 1)

    first = repository.get_version(plan.plan_id, 1)
    latest = repository.get(plan.plan_id)

    assert first is not None and latest is not None
    assert first.topics == plan.topics and first.focus == FOCUS
    assert [t.topic_id for t in latest.topics][-1] == "agentcore-memory"
    assert latest.focus is not None and latest.focus.method == "strands"
    assert latest.what_changed is not None
    assert latest.what_changed.topics_added == ("agentcore-memory",)
    assert latest.what_changed.topics_removed == ("tools-and-mcp",)


def test_a_plan_from_before_goal_shaping_has_no_snapshot(
    repository: DynamoDBPlanRepository,
) -> None:
    plan = create_plan(
        PlanRequest("aws-bedrock-agentcore", "Old", 120, 4),
        AWS_BEDROCK_AGENTCORE,
        str(uuid4()),
        "c",
    )
    repository.create(replace(plan, learner_id="l1", created_at="t", topics=()))

    stored = repository.get(plan.plan_id)

    assert stored is not None and stored.topics == () and stored.focus is None
