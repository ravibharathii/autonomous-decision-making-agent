"""Contract tests for creating a study plan."""

from uuid import UUID

from fastapi.testclient import TestClient

from study_planner_api.domain import StudyPlan
from study_planner_api.main import create_app
from study_planner_api.repository import PlanAlreadyExistsError


def test_create_plan_returns_persistable_version_one_contract(client: TestClient) -> None:
    """A valid planning request returns the complete public API contract."""
    request = {
        "subject_id": "aws-bedrock-agentcore",
        "goal": "Deploy a working AgentCore agent",
        "weekly_minutes": 300,
        "target_weeks": 8,
    }

    response = client.post("/plans", json=request)

    assert response.status_code == 201
    body = response.json()
    UUID(body["plan_id"])
    UUID(body["correlation_id"])
    assert response.headers["X-Correlation-ID"] == body["correlation_id"]
    assert body == {
        "plan_id": body["plan_id"],
        "correlation_id": body["correlation_id"],
        "version": 1,
        "status": "active",
        "subject_id": request["subject_id"],
        "goal": request["goal"],
        "weekly_minutes": request["weekly_minutes"],
        "target_weeks": request["target_weeks"],
        "activities": [
            {"sequence": 1, "topic_id": "agent-fundamentals"},
            {"sequence": 2, "topic_id": "strands-fundamentals"},
            {"sequence": 3, "topic_id": "bedrock-models"},
            {"sequence": 4, "topic_id": "tools-and-mcp"},
            {"sequence": 5, "topic_id": "agentcore-runtime"},
        ],
    }


def test_create_plan_rejects_invalid_time_constraints(client: TestClient) -> None:
    """Non-positive time constraints never create a plan."""
    response = client.post(
        "/plans",
        json={
            "subject_id": "aws-bedrock-agentcore",
            "goal": "Deploy a working AgentCore agent",
            "weekly_minutes": 0,
            "target_weeks": -1,
        },
    )

    assert response.status_code == 422


def test_local_browser_origin_can_create_a_plan(client: TestClient) -> None:
    response = client.options(
        "/plans",
        headers={
            "Origin": "http://127.0.0.1:3000",
            "Access-Control-Request-Method": "POST",
        },
    )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:3000"


def test_create_plan_rejects_unknown_subject(client: TestClient) -> None:
    """Only configured curricula can be planned."""
    response = client.post(
        "/plans",
        json={
            "subject_id": "unknown",
            "goal": "Learn something",
            "weekly_minutes": 60,
            "target_weeks": 2,
        },
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Curriculum 'unknown' was not found"}


def test_create_plan_reports_repository_conflict() -> None:
    """A conditional persistence conflict has a stable HTTP representation."""

    class ConflictingRepository:
        def create(self, plan: StudyPlan) -> None:
            raise PlanAlreadyExistsError(plan.plan_id)

        def get(self, plan_id: str) -> StudyPlan | None:
            return None

    with TestClient(create_app(ConflictingRepository())) as conflict_client:
        response = conflict_client.post(
            "/plans",
            json={
                "subject_id": "aws-bedrock-agentcore",
                "goal": "Deploy a working AgentCore agent",
                "weekly_minutes": 300,
                "target_weeks": 8,
            },
        )

    assert response.status_code == 409
    assert response.json() == {"detail": "Plan already exists"}


def test_application_lazily_builds_default_repository(monkeypatch: object) -> None:
    """The production application initializes its DynamoDB adapter on first use."""
    typed_monkeypatch = monkeypatch

    class DefaultRepository:
        def __init__(self) -> None:
            self.plans: dict[str, StudyPlan] = {}

        def create(self, plan: StudyPlan) -> None:
            self.plans[plan.plan_id] = plan

        def get(self, plan_id: str) -> StudyPlan | None:
            return self.plans.get(plan_id)

    repository = DefaultRepository()
    typed_monkeypatch.setattr(
        "study_planner_api.main.DynamoDBPlanRepository.from_environment",
        lambda: repository,
    )
    with TestClient(create_app()) as default_client:
        response = default_client.post(
            "/plans",
            json={
                "subject_id": "aws-bedrock-agentcore",
                "goal": "Deploy a working AgentCore agent",
                "weekly_minutes": 300,
                "target_weeks": 8,
            },
        )

    assert response.status_code == 201



def test_create_plan_for_azure_ai_foundry_respects_branching_prerequisites(
    client: TestClient,
) -> None:
    """A second configured curriculum completes the same journey with no planner changes."""
    response = client.post(
        "/plans",
        json={
            "subject_id": "azure-ai-foundry",
            "goal": "Ship an evaluated Foundry agent",
            "weekly_minutes": 180,
            "target_weeks": 6,
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["subject_id"] == "azure-ai-foundry"
    assert body["activities"] == [
        {"sequence": 1, "topic_id": "agent-fundamentals"},
        {"sequence": 2, "topic_id": "foundry-projects"},
        {"sequence": 3, "topic_id": "azure-openai-models"},
        {"sequence": 4, "topic_id": "foundry-agent-service"},
        {"sequence": 5, "topic_id": "tools-and-connectors"},
        {"sequence": 6, "topic_id": "evaluation-and-tracing"},
    ]
