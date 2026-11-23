"""Contract tests for retrieving a study plan."""

from fastapi.testclient import TestClient

from study_planner_api.domain import PlanActivity, StudyPlan
from study_planner_api.repository import PlanRepository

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


def test_get_plan_still_returns_a_slice_one_plan_without_generation_metadata(
    client: TestClient, repository: PlanRepository
) -> None:
    """Plans persisted before Slice 2 load unchanged, with null explanations and metadata."""
    plan_id = "11111111-1111-1111-1111-111111111111"
    repository.create(
        StudyPlan(
            plan_id=plan_id,
            correlation_id="correlation-1",
            version=1,
            status="active",
            subject_id="aws-bedrock-agentcore",
            goal="Older goal",
            weekly_minutes=60,
            target_weeks=1,
            activities=(PlanActivity(sequence=1, topic_id="agent-fundamentals"),),
        )
    )

    body = client.get(f"/plans/{plan_id}").json()

    assert body["generation"] is None
    assert body["activities"] == [
        {
            "sequence": 1,
            "topic_id": "agent-fundamentals",
            "explanation": None,
            "updates": [],
            "suggested_minutes": None,
            "citations": [],
            "progress_status": "not_started",
            "resources": None,
        }
    ]
