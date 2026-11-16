"""Unit tests for choosing DynamoDB Local or the AWS table (AC-04)."""

from typing import Any

import pytest

from study_planner_api.dynamodb_repository import (
    DynamoDBPlanRepository,
    RepositoryConfigurationError,
    repository_factory,
)


def captured_resource(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    calls: dict[str, Any] = {}

    class Resource:
        def Table(self, name: str) -> str:  # noqa: N802 - mirrors the boto3 API
            calls["table"] = name
            return f"table:{name}"

    def fake_resource(service: str, **kwargs: Any) -> Resource:
        calls["service"] = service
        calls["kwargs"] = kwargs
        return Resource()

    monkeypatch.setattr("study_planner_api.dynamodb_repository.boto3.resource", fake_resource)
    return calls


def test_local_is_the_default_and_uses_dynamodb_local(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = captured_resource(monkeypatch)

    repository = repository_factory({})()

    assert isinstance(repository, DynamoDBPlanRepository)
    assert calls["kwargs"]["endpoint_url"] == "http://localhost:8001"
    assert calls["kwargs"]["aws_access_key_id"] == "local"
    assert calls["table"] == "study-planner"


def test_aws_uses_the_real_table_and_the_standard_credential_chain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = captured_resource(monkeypatch)

    repository_factory({"DATA_BACKEND": "aws"})()

    assert calls["service"] == "dynamodb"
    assert calls["kwargs"] == {"region_name": "us-east-2"}
    assert calls["table"] == "study-planner"


def test_unknown_backend_is_rejected_before_any_connection() -> None:
    with pytest.raises(RepositoryConfigurationError, match="DATA_BACKEND must be local or aws"):
        repository_factory({"DATA_BACKEND": "postgres"})
