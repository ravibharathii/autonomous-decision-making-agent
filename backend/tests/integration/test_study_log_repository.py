"""Slice 5b: study logs and their audit events in the plan's partition, against DynamoDB Local
(AC-04 to AC-06)."""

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
from study_planner_api.domain import PlanRequest, StudyPlan, TopicProgress
from study_planner_api.dynamodb_repository import DynamoDBPlanRepository
from study_planner_api.planner import create_plan
from study_planner_api.repository import PlanNotFoundError
from study_planner_api.study_log_repository import DynamoDBStudyLogRepository
from study_planner_api.study_log_service import LogEvent, StudyLog, TransitionConflictError
from study_planner_api.table_schema import table_definition

ENDPOINT_URL = os.environ.get("DYNAMODB_ENDPOINT_URL", "http://localhost:8001")
TABLE_NAME = "study-planner-slice-05b-test"
LEARNER = "9b2f1c3e-0000-4000-8000-000000000001"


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
    created = resource.create_table(**table_definition(TABLE_NAME))
    created.wait_until_exists()
    yield created
    created.delete()


@pytest.fixture
def plans(table: Any) -> DynamoDBPlanRepository:
    return DynamoDBPlanRepository(table)


@pytest.fixture
def logs(table: Any) -> DynamoDBStudyLogRepository:
    return DynamoDBStudyLogRepository(table)


def stored_plan(plans: DynamoDBPlanRepository) -> StudyPlan:
    plan = create_plan(
        PlanRequest("aws-bedrock-agentcore", "Ship an agent", 120, 4),
        AWS_BEDROCK_AGENTCORE,
        str(uuid4()),
        "corr",
    )
    plan = replace(plan, learner_id=LEARNER, created_at="2026-11-22T09:00:00.000Z")
    plans.create(plan)
    return plan


def new_log(plan: StudyPlan, created_at: str = "2026-11-22T09:00:00.000Z") -> StudyLog:
    log_id = str(uuid4())
    return StudyLog(
        log_id=log_id,
        plan_id=plan.plan_id,
        learner_id=LEARNER,
        repository="o/r",
        status="awaiting_approval",
        title="Week 1",
        body=f"Done.\n\n---\nstudy-log-id: {log_id}",
        content_sha256="a" * 64,
        source="agent",
        fallback_reason=None,
        provider="fake",
        model_id="fake-drafter-v1",
        prompt_version="study_log_v1",
        created_at=created_at,
        expires_at="2026-11-23T09:00:00.000Z",
        events=(LogEvent(1, "drafted", created_at, "agent", "a" * 64),),
    )


def event(log: StudyLog, kind: str, offset: int = 1, **fields: Any) -> LogEvent:
    return LogEvent(
        len(log.events) + offset, kind, "2026-11-22T09:01:00.000Z", "system", "a" * 64, **fields
    )


def test_a_log_round_trips_with_its_events(
    plans: DynamoDBPlanRepository, logs: DynamoDBStudyLogRepository
) -> None:
    plan = stored_plan(plans)
    log = new_log(plan)

    logs.create(log)

    assert logs.get(plan.plan_id, log.log_id) == log
    assert logs.get(plan.plan_id, str(uuid4())) is None
    assert logs.list(plan.plan_id) == [log]


def test_only_the_plan_s_owner_can_create_a_log(
    plans: DynamoDBPlanRepository, logs: DynamoDBStudyLogRepository
) -> None:
    plan = stored_plan(plans)

    with pytest.raises(PlanNotFoundError):
        logs.create(replace(new_log(plan), learner_id=str(uuid4())))
    with pytest.raises(PlanNotFoundError):
        logs.create(replace(new_log(plan), plan_id=str(uuid4())))


def test_a_transition_updates_the_log_and_appends_events(
    plans: DynamoDBPlanRepository, logs: DynamoDBStudyLogRepository, table: Any
) -> None:
    plan = stored_plan(plans)
    log = new_log(plan)
    logs.create(log)

    sent = logs.transition(
        replace(
            log,
            status="sent",
            sending_at="2026-11-22T09:01:00.000Z",
            issue_number=3,
            issue_url="https://github.com/o/r/issues/3",
        ),
        frozenset({"awaiting_approval"}),
        (event(log, "sending"), event(log, "sent", 2, github_status=201, issue_number=3)),
    )

    assert logs.get(plan.plan_id, log.log_id) == sent
    assert [e.type for e in sent.events] == ["drafted", "sending", "sent"]
    assert sent.events[2].issue_number == 3
    items = table.query(KeyConditionExpression=Key("PK").eq(f"PLAN#{plan.plan_id}"))["Items"]
    assert sorted(i["SK"] for i in items if i["SK"].startswith("LOG#")) == [
        f"LOG#{log.log_id}",
        f"LOG#{log.log_id}#EVENT#001",
        f"LOG#{log.log_id}#EVENT#002",
        f"LOG#{log.log_id}#EVENT#003",
    ]


def test_a_transition_from_an_unexpected_status_changes_nothing(
    plans: DynamoDBPlanRepository, logs: DynamoDBStudyLogRepository
) -> None:
    plan = stored_plan(plans)
    log = new_log(plan)
    logs.create(log)

    with pytest.raises(TransitionConflictError):
        logs.transition(replace(log, status="sent"), frozenset({"sending"}), (event(log, "sent"),))
    assert logs.get(plan.plan_id, log.log_id) == log


def test_two_concurrent_approvals_have_exactly_one_winner(
    plans: DynamoDBPlanRepository, logs: DynamoDBStudyLogRepository
) -> None:
    plan = stored_plan(plans)
    log = new_log(plan)
    logs.create(log)
    start = threading.Barrier(2)
    outcomes: list[str] = []

    def approve() -> None:
        start.wait()
        try:
            logs.transition(
                replace(log, status="sending"),
                frozenset({"awaiting_approval"}),
                (event(log, "approved"), event(log, "sending", 2)),
            )
            outcomes.append("won")
        except TransitionConflictError:
            outcomes.append("lost")

    threads = [threading.Thread(target=approve) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(outcomes) == ["lost", "won"]
    stored = logs.get(plan.plan_id, log.log_id)
    assert stored is not None and len(stored.events) == 3


def test_logs_are_listed_newest_first_and_never_disturb_the_plan(
    plans: DynamoDBPlanRepository, logs: DynamoDBStudyLogRepository
) -> None:
    plan = stored_plan(plans)
    plans.record_progress(plan.plan_id, LEARNER, TopicProgress("agent-fundamentals", "done", "t"))
    before = plans.get(plan.plan_id)
    older = new_log(plan, "2026-11-22T09:00:00.000Z")
    newer = new_log(plan, "2026-11-22T10:00:00.000Z")
    logs.create(older)
    logs.create(newer)

    assert [log.log_id for log in logs.list(plan.plan_id)] == [newer.log_id, older.log_id]
    assert plans.get(plan.plan_id) == before
    assert plans.get_version(plan.plan_id, 1) == before
    assert logs.list(str(uuid4())) == []


def test_other_errors_are_not_swallowed(logs: DynamoDBStudyLogRepository) -> None:
    class Broken:
        name = "missing"

        class meta:  # noqa: N801
            class client:  # noqa: N801
                @staticmethod
                def transact_write_items(**_: Any) -> None:
                    raise ClientError({"Error": {"Code": "ValidationException"}}, "Transact")

    broken = DynamoDBStudyLogRepository(Broken())
    log = new_log(
        replace(
            create_plan(
                PlanRequest("aws-bedrock-agentcore", "g", 60, 1), AWS_BEDROCK_AGENTCORE, "p", "c"
            ),
            learner_id=LEARNER,
        )
    )
    with pytest.raises(ClientError):
        broken.create(log)
    with pytest.raises(ClientError):
        broken.transition(log, frozenset({"awaiting_approval"}), ())


def test_every_page_of_a_large_partition_is_read(
    plans: DynamoDBPlanRepository, logs: DynamoDBStudyLogRepository, table: Any
) -> None:
    plan = stored_plan(plans)
    log = new_log(plan)
    logs.create(log)
    pages: list[dict[str, Any]] = []

    class Paged:
        name = table.name
        meta = table.meta

        def query(self, **query: Any) -> dict[str, Any]:
            pages.append(query)
            items = table.query(**{k: v for k, v in query.items() if k != "ExclusiveStartKey"})
            if "ExclusiveStartKey" in query:
                return {"Items": items["Items"][1:]}
            return {"Items": items["Items"][:1], "LastEvaluatedKey": {"PK": "x", "SK": "y"}}

    assert DynamoDBStudyLogRepository(Paged()).get(plan.plan_id, log.log_id) == log
    assert len(pages) == 2 and pages[1]["ExclusiveStartKey"] == {"PK": "x", "SK": "y"}
