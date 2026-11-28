"""Unit tests for DynamoDB adapter construction and error propagation."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError

from study_planner_api.curricula import get_curriculum
from study_planner_api.domain import PlanRequest, StudyPlan, TopicProgress
from study_planner_api.dynamodb_repository import DynamoDBPlanRepository
from study_planner_api.planner import create_plan


def plan() -> object:
    """Return a complete plan without relying on another test module."""
    return create_plan(
        PlanRequest(
            subject_id="aws-bedrock-agentcore",
            goal="Deploy a working AgentCore agent",
            weekly_minutes=300,
            target_weeks=8,
        ),
        get_curriculum("aws-bedrock-agentcore"),
        "plan-1",
        "correlation-1",
    )


def test_from_environment_builds_local_repository(monkeypatch: object) -> None:
    """Local mode never forwards real AWS credentials or region to DynamoDB Local."""
    typed_monkeypatch = monkeypatch
    table = Mock()
    resource = Mock()
    resource.Table.return_value = table
    boto_resource = Mock(return_value=resource)
    typed_monkeypatch.setenv("DYNAMODB_ENDPOINT_URL", "http://example:9000")
    typed_monkeypatch.setenv("DYNAMODB_TABLE_NAME", "plans-test")
    typed_monkeypatch.setenv("AWS_REGION", "us-west-2")
    typed_monkeypatch.setenv("AWS_ACCESS_KEY_ID", "key")
    typed_monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "secret")
    typed_monkeypatch.setattr("study_planner_api.dynamodb_repository.boto3.resource", boto_resource)

    repository = DynamoDBPlanRepository.from_environment()

    assert isinstance(repository, DynamoDBPlanRepository)
    boto_resource.assert_called_once_with(
        "dynamodb",
        endpoint_url="http://example:9000",
        region_name="us-east-1",
        aws_access_key_id="local",
        aws_secret_access_key="local",
    )
    resource.Table.assert_called_once_with("plans-test")


def test_create_reraises_unexpected_client_error() -> None:
    """Only conditional transaction cancellation maps to a domain conflict."""
    client = Mock()
    error = ClientError(
        {"Error": {"Code": "InternalServerError", "Message": "unexpected"}},
        "TransactWriteItems",
    )
    client.transact_write_items.side_effect = error
    table = SimpleNamespace(name="plans", meta=SimpleNamespace(client=client))
    repository = DynamoDBPlanRepository(table)

    with pytest.raises(ClientError) as raised:
        repository.create(plan())

    assert raised.value is error


def test_record_progress_reraises_unexpected_client_error() -> None:
    """Only a failed ownership condition maps to PlanNotFoundError."""
    client = Mock()
    error = ClientError(
        {"Error": {"Code": "ProvisionedThroughputExceededException", "Message": "busy"}},
        "TransactWriteItems",
    )
    client.transact_write_items.side_effect = error
    table = SimpleNamespace(name="plans", meta=SimpleNamespace(client=client))

    with pytest.raises(ClientError) as raised:
        DynamoDBPlanRepository(table).record_progress(
            "plan-1", "learner-1", TopicProgress("agent-fundamentals", "done", "t")
        )

    assert raised.value is error


def test_create_version_reraises_unexpected_client_error() -> None:
    """Only a failed version or owner condition maps to VersionConflictError."""
    client = Mock()
    error = ClientError(
        {"Error": {"Code": "InternalServerError", "Message": "busy"}}, "TransactWriteItems"
    )
    client.transact_write_items.side_effect = error
    table = SimpleNamespace(name="plans", meta=SimpleNamespace(client=client))
    plan = StudyPlan("plan-1", "c", 2, "active", "s", "g", 60, 2, (), learner_id="learner-1")

    with pytest.raises(ClientError) as raised:
        DynamoDBPlanRepository(table).create_version(plan, expected_version=1)

    assert raised.value is error
    (transaction,) = client.transact_write_items.call_args.kwargs.values()
    version_item = transaction[1]["Put"]["Item"]
    assert "generation" not in version_item and "what_changed" not in version_item
    assert "reason" not in version_item


def test_put_resources_and_the_youtube_count_reraise_unexpected_client_errors() -> None:
    """Slice 5f: only a failed ownership or limit condition has a domain meaning."""
    from study_planner_api.domain import TopicResources
    from study_planner_api.dynamodb_repository import DynamoDBQuota

    error = ClientError(
        {"Error": {"Code": "InternalServerError", "Message": "busy"}}, "TransactWriteItems"
    )
    client = Mock()
    client.transact_write_items.side_effect = error
    table = SimpleNamespace(name="plans", meta=SimpleNamespace(client=client))
    found = TopicResources("t", (), "agent", "native", "bedrock", "m", "now")

    with pytest.raises(ClientError) as raised:
        DynamoDBPlanRepository(table).put_resources("plan-1", "learner-1", found)
    assert raised.value is error

    counting = Mock()
    counting.update_item.side_effect = error
    with pytest.raises(ClientError):
        DynamoDBQuota(counting, limit=80, today=lambda: "2026-11-22").take()
