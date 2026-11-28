"""Slice 4a: a learner's plans (GSI plans-by-learner) and progress, against DynamoDB Local."""

import base64
import json
import os
from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from uuid import uuid4

import boto3
import pytest
from botocore.exceptions import ClientError
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.curricula import get_curriculum
from study_planner_api.domain import PlanRequest, StudyPlan, TopicProgress
from study_planner_api.dynamodb_repository import DynamoDBPlanRepository
from study_planner_api.planner import create_plan
from study_planner_api.repository import InvalidCursorError, PlanNotFoundError
from study_planner_api.table_schema import (
    PLANS_BY_LEARNER,
    ensure_plans_index,
    table_definition,
)

ENDPOINT_URL = os.environ.get("DYNAMODB_ENDPOINT_URL", "http://localhost:8001")
TABLE_NAME = "study-planner-slice-04a-test"


def _resource() -> Any:
    return boto3.resource(
        "dynamodb",
        endpoint_url=ENDPOINT_URL,
        region_name="us-east-1",
        aws_access_key_id="local",
        aws_secret_access_key="local",
    )


def _drop(resource: Any, name: str) -> None:
    try:
        existing = resource.Table(name)
        existing.delete()
        existing.wait_until_not_exists()
    except ClientError as error:
        if error.response["Error"]["Code"] != "ResourceNotFoundException":
            raise


@pytest.fixture(scope="module")
def table() -> Iterator[Any]:
    """A fresh table built from the same definition the local setup script uses."""
    resource = _resource()
    _drop(resource, TABLE_NAME)
    created = resource.create_table(**table_definition(TABLE_NAME))
    created.wait_until_exists()
    yield created
    _drop(resource, TABLE_NAME)


@pytest.fixture
def repository(table: Any) -> DynamoDBPlanRepository:
    return DynamoDBPlanRepository(table)


def learner() -> str:
    return str(uuid4())


def make_plan(learner_id: str | None, created_at: str | None) -> StudyPlan:
    plan = create_plan(
        PlanRequest("aws-bedrock-agentcore", "Deploy an agent", 300, 8),
        get_curriculum("aws-bedrock-agentcore"),
        str(uuid4()),
        str(uuid4()),
    )
    return replace(plan, learner_id=learner_id, created_at=created_at)


def test_a_learner_lists_only_their_own_plans_newest_first(
    repository: DynamoDBPlanRepository,
) -> None:
    me, other = learner(), learner()
    older = make_plan(me, "2026-11-21T10:00:00.000Z")
    newer = make_plan(me, "2026-11-21T11:00:00.000Z")
    for plan in (older, newer, make_plan(other, "2026-11-21T12:00:00.000Z")):
        repository.create(plan)
    repository.create(make_plan(None, None))  # created before Slice 4a: no learner

    page = repository.list_by_learner(me)

    assert [summary.plan_id for summary in page.plans] == [newer.plan_id, older.plan_id]
    assert page.next_cursor is None
    first = page.plans[0]
    assert (first.subject_id, first.goal, first.status, first.created_at) == (
        "aws-bedrock-agentcore",
        "Deploy an agent",
        newer.status,
        "2026-11-21T11:00:00.000Z",
    )


def test_a_learner_with_no_plans_gets_an_empty_page(repository: DynamoDBPlanRepository) -> None:
    page = repository.list_by_learner(learner())

    assert page.plans == ()
    assert page.next_cursor is None


def test_plans_are_paged_with_an_opaque_cursor(repository: DynamoDBPlanRepository) -> None:
    me = learner()
    plans = [make_plan(me, f"2026-11-21T1{n}:00:00.000Z") for n in range(5)]
    for plan in plans:
        repository.create(plan)
    newest_first = [plan.plan_id for plan in reversed(plans)]

    first = repository.list_by_learner(me, limit=2)
    second = repository.list_by_learner(me, cursor=first.next_cursor, limit=2)
    third = repository.list_by_learner(me, cursor=second.next_cursor, limit=2)

    assert [s.plan_id for s in first.plans + second.plans + third.plans] == newest_first
    assert first.next_cursor is not None and second.next_cursor is not None
    assert third.next_cursor is None


def test_the_cursor_cannot_read_another_learners_plans(
    repository: DynamoDBPlanRepository,
) -> None:
    other = learner()
    for n in range(2):
        repository.create(make_plan(other, f"2026-11-21T1{n}:00:00.000Z"))
    their_cursor = repository.list_by_learner(other, limit=1).next_cursor

    with pytest.raises(InvalidCursorError):
        repository.list_by_learner(learner(), cursor=their_cursor)


@pytest.mark.parametrize(
    "cursor",
    [
        "not base64 !",
        base64.urlsafe_b64encode(b"not json").decode(),
        base64.urlsafe_b64encode(b"[1, 2]").decode(),
        base64.urlsafe_b64encode(json.dumps({"PK": "x"}).encode()).decode(),
        base64.urlsafe_b64encode(
            json.dumps({"PK": 1, "SK": "META", "GSI1PK": "a", "GSI1SK": "b"}).encode()
        ).decode(),
    ],
)
def test_a_malformed_cursor_is_rejected(repository: DynamoDBPlanRepository, cursor: str) -> None:
    with pytest.raises(InvalidCursorError):
        repository.list_by_learner(learner(), cursor=cursor)


def test_the_index_is_sparse_and_holds_only_the_list_fields(
    repository: DynamoDBPlanRepository, table: Any
) -> None:
    me = learner()
    plan = make_plan(me, "2026-11-21T10:00:00.000Z")
    repository.create(plan)
    repository.record_progress(
        plan.plan_id, me, TopicProgress(plan.activities[0].topic_id, "done", "t")
    )

    items = table.query(
        IndexName=PLANS_BY_LEARNER,
        KeyConditionExpression="GSI1PK = :pk",
        ExpressionAttributeValues={":pk": f"LEARNER#{me}"},
    )["Items"]

    assert len(items) == 1  # neither activities nor progress enter the index
    assert set(items[0]) == {
        "PK",
        "SK",
        "GSI1PK",
        "GSI1SK",
        "plan_id",
        "subject_id",
        "goal",
        "status",
        "created_at",
    }


def test_a_plan_round_trips_its_learner_and_creation_time(
    repository: DynamoDBPlanRepository,
) -> None:
    plan = make_plan(learner(), "2026-11-21T10:00:00.000Z")
    repository.create(plan)

    assert repository.get(plan.plan_id) == replace(plan, latest_version=1)


def test_progress_is_recorded_per_topic_and_restored_with_the_plan(
    repository: DynamoDBPlanRepository,
) -> None:
    me = learner()
    plan = make_plan(me, "2026-11-21T10:00:00.000Z")
    repository.create(plan)
    first, second = plan.activities[0].topic_id, plan.activities[1].topic_id

    repository.record_progress(plan.plan_id, me, TopicProgress(first, "in_progress", "t1"))
    repository.record_progress(plan.plan_id, me, TopicProgress(second, "done", "t2"))
    repository.record_progress(plan.plan_id, me, TopicProgress(first, "done", "t3"))

    restored = repository.get(plan.plan_id)
    assert restored is not None
    assert restored.progress == (
        TopicProgress(first, "done", "t3"),
        TopicProgress(second, "done", "t2"),
    )
    # Recording progress never changes the plan or its activities.
    assert replace(restored, progress=()) == replace(plan, latest_version=1)


def test_repeating_a_progress_update_is_harmless(repository: DynamoDBPlanRepository) -> None:
    me = learner()
    plan = make_plan(me, "2026-11-21T10:00:00.000Z")
    repository.create(plan)
    update = TopicProgress(plan.activities[0].topic_id, "done", "t1")

    repository.record_progress(plan.plan_id, me, update)
    repository.record_progress(plan.plan_id, me, update)

    restored = repository.get(plan.plan_id)
    assert restored is not None and restored.progress == (update,)


def test_progress_on_another_learners_or_an_unknown_plan_is_refused(
    repository: DynamoDBPlanRepository,
) -> None:
    owner = learner()
    plan = make_plan(owner, "2026-11-21T10:00:00.000Z")
    repository.create(plan)
    legacy = make_plan(None, None)
    repository.create(legacy)
    update = TopicProgress(plan.activities[0].topic_id, "done", "t1")

    for plan_id in (plan.plan_id, legacy.plan_id, str(uuid4())):
        with pytest.raises(PlanNotFoundError):
            repository.record_progress(plan_id, learner(), update)

    restored = repository.get(plan.plan_id)
    assert restored is not None and restored.progress == ()


def test_the_list_query_and_progress_write_are_traced(
    repository: DynamoDBPlanRepository, spans: InMemorySpanExporter
) -> None:
    me = learner()
    plan = make_plan(me, "2026-11-21T10:00:00.000Z")
    repository.create(plan)
    spans.clear()

    repository.list_by_learner(me)
    repository.record_progress(
        plan.plan_id, me, TopicProgress(plan.activities[0].topic_id, "done", "t")
    )

    finished = {span.name: span for span in spans.get_finished_spans()}
    assert "DynamoDB.TransactWriteItems" in finished
    query = finished["DynamoDB.Query"]
    assert query.attributes is not None
    assert PLANS_BY_LEARNER in str(query.attributes.get("aws.dynamodb.index_name"))


def test_an_existing_local_table_gains_the_index() -> None:
    """Developers' DynamoDB Local tables from earlier slices are upgraded in place."""
    resource = _resource()
    name = "study-planner-slice-04a-upgrade-test"
    _drop(resource, name)
    legacy = table_definition(name)
    del legacy["GlobalSecondaryIndexes"]
    legacy["AttributeDefinitions"] = legacy["AttributeDefinitions"][:2]
    resource.create_table(**legacy).wait_until_exists()
    client = resource.meta.client

    assert ensure_plans_index(client, name) is True
    assert ensure_plans_index(client, name) is False

    indexes = client.describe_table(TableName=name)["Table"]["GlobalSecondaryIndexes"]
    assert [index["IndexName"] for index in indexes] == [PLANS_BY_LEARNER]
    _drop(resource, name)
