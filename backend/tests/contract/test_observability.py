"""Contract tests for request correlation."""

import logging
from uuid import UUID

from fastapi.testclient import TestClient


def test_create_plan_logs_the_returned_correlation_id(
    client: TestClient, caplog: object
) -> None:
    """One safe correlation identifier connects the response and backend log."""
    typed_caplog = caplog
    with typed_caplog.at_level(logging.INFO, logger="study_planner_api"):
        response = client.post(
            "/plans",
            json={
                "subject_id": "aws-bedrock-agentcore",
                "goal": "Deploy a working AgentCore agent",
                "weekly_minutes": 300,
                "target_weeks": 8,
            },
        )

    correlation_id = response.headers["X-Correlation-ID"]
    UUID(correlation_id)
    assert any(correlation_id in record.message for record in typed_caplog.records)
    messages = [record.message for record in typed_caplog.records]
    assert any(
        "source=agent provider=fake model_id=fake-explainer-v1" in message for message in messages
    )
    assert all("Deploy a working" not in message for message in messages)
    assert all("builds on the earlier steps" not in message for message in messages)
