"""Slice 4c: immutable plan versions in one item collection, against DynamoDB Local."""

import os
import threading
from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from uuid import uuid4

import boto3
import pytest
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from study_planner_api.curricula import AWS_BEDROCK_AGENTCORE
from study_planner_api.domain import (
    ConstraintChange,
    GenerationMetadata,
    PlanRequest,
    PlanVersionSummary,
    StudyPlan,
    TopicMinutesChange,
    TopicProgress,
    WhatChanged,
)
from study_planner_api.dynamodb_repository import DynamoDBPlanRepository
from study_planner_api.explainer import explain_plan
from study_planner_api.fake_explainer import FakePlanExplainer
from study_planner_api.planner import create_plan
from study_planner_api.repository import VersionConflictError
from study_planner_api.revision import RevisionChanges, revise_plan
from study_planner_api.table_schema import table_definition
from tests.doubles import material_service

ENDPOINT_URL = os.environ.get("DYNAMODB_ENDPOINT_URL", "http://localhost:8001")
TABLE_NAME = "study-planner-slice-04c-test"
CREATED = "2026-11-21T10:00:00.000Z"


def _drop(resource: Any) -> None:
    try:
        existing = resource.Table(TABLE_NAME)
        existing.delete()
        existing.wait_until_not_exists()
    except ClientError as error:
        if error.response["Error"]["Code"] != "ResourceNotFoundException":
            raise


@pytest.fixture(scope="module")
def table() -> Iterator[Any]:
    resource = boto3.resource(
        "dynamodb",
        endpoint_url=ENDPOINT_URL,
        region_name="us-east-1",
        aws_access_key_id="local",
        aws_secret_access_key="local",
    )
    _drop(resource)
    created = resource.create_table(**table_definition(TABLE_NAME))
    created.wait_until_exists()
    yield created
    _drop(resource)


@pytest.fixture
def repository(table: Any) -> DynamoDBPlanRepository:
    return DynamoDBPlanRepository(table)


def stored_plan(repository: DynamoDBPlanRepository, learner_id: str = "learner-1") -> StudyPlan:
    plan = create_plan(
        PlanRequest("aws-bedrock-agentcore", "Ship an agent", 300, 8),
        AWS_BEDROCK_AGENTCORE,
        str(uuid4()),
        "correlation-1",
        focus_topic_id="agentcore-runtime",  # Slice 5d: the original five-topic path
    )
    plan = explain_plan(plan, AWS_BEDROCK_AGENTCORE, FakePlanExplainer(), 5, material_service())
    plan = replace(plan, learner_id=learner_id, created_at=CREATED)
    repository.create(plan)
    stored = repository.get(plan.plan_id)
    assert stored is not None
    return stored


def revision(plan: StudyPlan, now: str = "2026-11-21T11:00:00.000Z", **changes: Any) -> StudyPlan:
    return revise_plan(
        plan,
        RevisionChanges(**changes),
        AWS_BEDROCK_AGENTCORE,
        FakePlanExplainer(),
        5,
        material_service(),
        "correlation-2",
        now,
    )


def raw_items(table: Any, plan_id: str) -> list[dict[str, Any]]:
    response = table.query(KeyConditionExpression=Key("PK").eq(f"PLAN#{plan_id}"))
    return sorted(response["Items"], key=lambda item: item["SK"])


def test_a_plan_from_before_this_slice_is_version_one(repository: DynamoDBPlanRepository) -> None:
    plan = stored_plan(repository)

    assert (plan.version, plan.latest_version) == (1, 1)
    assert (plan.reason, plan.what_changed) == (None, None)
    assert repository.get_version(plan.plan_id, 1) == plan
    assert repository.list_versions(plan.plan_id) == (
        PlanVersionSummary(1, CREATED, None, 300, 8, "Ship an agent"),
    )


def test_a_revision_is_stored_next_to_the_untouched_first_version(
    table: Any, repository: DynamoDBPlanRepository
) -> None:
    first = stored_plan(repository)
    repository.record_progress(
        first.plan_id, "learner-1", TopicProgress("agent-fundamentals", "done", CREATED)
    )
    first = repository.get(first.plan_id)
    assert first is not None
    before = [item for item in raw_items(table, first.plan_id) if not item["SK"].startswith("V#")]

    second = revision(first, weekly_minutes=120, reason="Less time now")
    repository.create_version(second, expected_version=1)

    latest = repository.get(first.plan_id)
    assert latest is not None
    assert (latest.version, latest.latest_version) == (2, 2)
    assert latest.activities == second.activities
    assert (latest.weekly_minutes, latest.goal, latest.reason) == (
        120,
        "Ship an agent",
        "Less time now",
    )
    assert latest.what_changed == second.what_changed
    assert latest.generation == second.generation
    assert latest.created_at == "2026-11-21T11:00:00.000Z"
    assert latest.correlation_id == "correlation-2"
    assert latest.progress == first.progress
    assert latest.learner_id == "learner-1"

    old = repository.get_version(first.plan_id, 1)
    assert old is not None
    assert replace(old, latest_version=1) == first
    assert old.latest_version == 2
    after = [item for item in raw_items(table, first.plan_id) if not item["SK"].startswith("V#")]
    assert [i for i in after if i["SK"] != "META"] == [i for i in before if i["SK"] != "META"]
    meta = next(i for i in after if i["SK"] == "META")
    assert meta["latest_version"] == 2
    assert {k: v for k, v in meta.items() if k != "latest_version"} == next(
        i for i in before if i["SK"] == "META"
    )


def test_version_items_use_their_own_sort_keys_and_stay_out_of_the_index(
    table: Any, repository: DynamoDBPlanRepository
) -> None:
    first = stored_plan(repository)
    repository.create_version(revision(first, target_weeks=6), expected_version=1)

    keys = [item["SK"] for item in raw_items(table, first.plan_id) if item["SK"].startswith("V#")]

    assert keys == ["V#0002"] + [f"V#0002#ACTIVITY#{n:04d}" for n in range(1, 6)]
    assert all(
        "GSI1PK" not in item for item in raw_items(table, first.plan_id) if item["SK"] != "META"
    )


def test_history_lists_every_version_oldest_first(repository: DynamoDBPlanRepository) -> None:
    first = stored_plan(repository)
    second = revision(first, weekly_minutes=120, reason="Less time")
    repository.create_version(second, expected_version=1)
    third = revision(second, now="2026-11-21T12:00:00.000Z", goal="Deploy to Runtime")
    repository.create_version(third, expected_version=2)

    assert repository.list_versions(first.plan_id) == (
        PlanVersionSummary(1, CREATED, None, 300, 8, "Ship an agent"),
        PlanVersionSummary(2, "2026-11-21T11:00:00.000Z", "Less time", 120, 8, "Ship an agent"),
        PlanVersionSummary(3, "2026-11-21T12:00:00.000Z", None, 120, 8, "Deploy to Runtime"),
    )
    middle = repository.get_version(first.plan_id, 2)
    assert middle is not None and (middle.version, middle.latest_version) == (2, 3)


def test_unknown_versions_and_plans_are_none(repository: DynamoDBPlanRepository) -> None:
    first = stored_plan(repository)

    assert repository.get_version(first.plan_id, 2) is None
    assert repository.get_version(first.plan_id, 0) is None
    assert repository.get_version(str(uuid4()), 1) is None
    assert repository.list_versions(str(uuid4())) is None


def test_a_stale_expected_version_writes_nothing(
    table: Any, repository: DynamoDBPlanRepository
) -> None:
    first = stored_plan(repository)
    repository.create_version(revision(first, weekly_minutes=120), expected_version=1)
    items = raw_items(table, first.plan_id)

    with pytest.raises(VersionConflictError):
        repository.create_version(
            replace(revision(first, weekly_minutes=60), version=3), expected_version=1
        )

    assert raw_items(table, first.plan_id) == items


def test_another_learner_cannot_add_a_version(repository: DynamoDBPlanRepository) -> None:
    first = stored_plan(repository)

    with pytest.raises(VersionConflictError):
        repository.create_version(
            replace(revision(first, weekly_minutes=120), learner_id="someone-else"),
            expected_version=1,
        )
    assert repository.get_version(first.plan_id, 2) is None


def test_two_concurrent_revisions_from_the_same_version_cannot_both_win(
    repository: DynamoDBPlanRepository,
) -> None:
    first = stored_plan(repository)
    candidates = [revision(first, weekly_minutes=120), revision(first, weekly_minutes=60)]
    start = threading.Barrier(2)
    outcomes: list[str] = []

    def attempt(candidate: StudyPlan) -> None:
        start.wait()
        try:
            repository.create_version(candidate, expected_version=1)
            outcomes.append("created")
        except VersionConflictError:
            outcomes.append("conflict")

    threads = [threading.Thread(target=attempt, args=(c,)) for c in candidates]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(outcomes) == ["conflict", "created"]
    latest = repository.get(first.plan_id)
    assert latest is not None and latest.version == 2
    assert latest.weekly_minutes in (120, 60)


def test_what_changed_and_baseline_versions_round_trip(repository: DynamoDBPlanRepository) -> None:
    first = stored_plan(repository)
    baseline = GenerationMetadata("baseline", "fake", "m", "v", 1, fallback_reason="model_error")
    what = WhatChanged(
        constraints=(ConstraintChange("goal", "Ship an agent", "Ship it"),),
        topics=(TopicMinutesChange("bedrock-models", 480, None),),
        frozen_topics=(),
    )
    second = replace(
        first,
        version=2,
        latest_version=2,
        goal="Ship it",
        activities=tuple(
            replace(a, explanation=None, suggested_minutes=None, citations=())
            for a in first.activities
        ),
        generation=baseline,
        what_changed=what,
        reason=None,
        created_at="2026-11-21T11:00:00.000Z",
    )

    repository.create_version(second, expected_version=1)

    assert repository.get(first.plan_id) == second
