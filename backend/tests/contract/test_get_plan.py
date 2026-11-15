"""Contract tests for retrieving a study plan."""

from fastapi.testclient import TestClient

VALID_REQUEST = {
    "subject_id": "aws-bedrock-agentcore",
    "goal": "Deploy a working AgentCore agent",
    "weekly_minutes": 300,
    "target_weeks": 8,
}


def test_get_plan_returns_the_created_plan(client: TestClient) -> None:
    """A persisted plan is returned without changing its representation."""
    created = client.post("/plans", json=VALID_REQUEST).json()

    response = client.get(f"/plans/{created['plan_id']}")

    assert response.status_code == 200
    assert response.json() == created


def test_get_plan_returns_not_found_for_unknown_id(client: TestClient) -> None:
    """Unknown plan IDs use a stable not-found response."""
    response = client.get("/plans/00000000-0000-0000-0000-000000000000")

    assert response.status_code == 404
    assert response.json() == {"detail": "Plan was not found"}
