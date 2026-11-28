"""Contract tests for creating a study plan."""

from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient

from study_planner_api.domain import StudyPlan
from study_planner_api.main import create_app
from study_planner_api.providers import ProviderConfigurationError
from study_planner_api.repository import PlanAlreadyExistsError
from tests.doubles import (
    LEARNER_HEADERS,
    FakePlanRepository,
    FakeRetriever,
    chunk,
    material_service,
)


def test_create_plan_returns_persistable_version_one_contract(client: TestClient) -> None:
    """A valid planning request returns the complete public API contract."""
    request = {
        "subject_id": "aws-bedrock-agentcore",
        "goal": "Deploy a working agent on AgentCore Runtime",
        "weekly_minutes": 300,
        "target_weeks": 8,
    }

    response = client.post("/plans", json=request)

    assert response.status_code == 201
    body = response.json()
    UUID(body["plan_id"])
    UUID(body["correlation_id"])
    assert response.headers["X-Correlation-ID"] == body["correlation_id"]
    assert len(body["activities"][0]["updates"]) == 1  # from the offline What's New feed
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
            {
                "sequence": index,
                "topic_id": topic_id,
                "explanation": (
                    f"Step {index} of 5 in AWS Bedrock AgentCore: "
                    "builds on the earlier steps toward your goal."
                ),
                "suggested_minutes": 480,
                "citations": [],
                "updates": body["activities"][0]["updates"] if index == 1 else [],
                "progress_status": "not_started",
                "resources": None,
            }
            for index, topic_id in enumerate(
                [
                    "agent-fundamentals",
                    "strands-fundamentals",
                    "bedrock-models",
                    "tools-and-mcp",
                    "agentcore-runtime",
                ],
                start=1,
            )
        ],
        "generation": {
            "source": "agent",
            "provider": "fake",
            "model_id": "fake-explainer-v1",
            "prompt_version": "plan_explainer_v5",
            "latency_ms": body["generation"]["latency_ms"],
            "input_tokens": 0,
            "output_tokens": 0,
            "fallback_reason": None,
            "searches": 1,
            "model_turns": None,
            "cost_usd": None,  # Slice 5c: only runs on Bedrock are priced
            "price_as_of": None,
        },
        "created_at": body["created_at"],
        "latest_version": 1,
        "reason": None,
        "what_changed": None,
        "model_id": "us.anthropic.claude-haiku-4-5-20251001-v1:0",  # Slice 5c: the default
        # Slice 5d: the goal picked the focus; the version stores its own topics.
        "topics": [
            {"topic_id": "agent-fundamentals", "title": "Agent Fundamentals", "prerequisites": []},
            {
                "topic_id": "strands-fundamentals",
                "title": "Strands Fundamentals",
                "prerequisites": ["agent-fundamentals"],
            },
            {
                "topic_id": "bedrock-models",
                "title": "Bedrock Models",
                "prerequisites": ["strands-fundamentals"],
            },
            {
                "topic_id": "tools-and-mcp",
                "title": "Tools and MCP",
                "prerequisites": ["bedrock-models"],
            },
            {
                "topic_id": "agentcore-runtime",
                "title": "AgentCore Runtime",
                "prerequisites": ["tools-and-mcp"],
            },
        ],
        "focus": {
            "topic_id": "agentcore-runtime",
            "title": "AgentCore Runtime",
            "reason": "Your goal mentions AgentCore Runtime.",
            "source": "keyword",
            "method": "keyword",
            "fallback_reason": None,
            "provider": "fake",
            "model_id": "keyword-focus-v1",
        },
        "subject_topic_count": 9,
        "curriculum": {
            "source": "curated",
            "subject_name": "AWS Bedrock AgentCore",
            "generator_model": None,
            "method": None,
            "attempts": None,
        },
    }


def test_create_plan_rejects_invalid_time_constraints(client: TestClient) -> None:
    """Non-positive time constraints never create a plan."""
    response = client.post(
        "/plans",
        json={
            "subject_id": "aws-bedrock-agentcore",
            "goal": "Deploy a working agent on AgentCore Runtime",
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

    class ConflictingRepository(FakePlanRepository):
        def create(self, plan: StudyPlan) -> None:
            raise PlanAlreadyExistsError(plan.plan_id)

    with TestClient(
        create_app(ConflictingRepository()), headers=LEARNER_HEADERS
    ) as conflict_client:
        response = conflict_client.post(
            "/plans",
            json={
                "subject_id": "aws-bedrock-agentcore",
                "goal": "Deploy a working agent on AgentCore Runtime",
                "weekly_minutes": 300,
                "target_weeks": 8,
            },
        )

    assert response.status_code == 409
    assert response.json() == {"detail": "Plan already exists"}


def test_application_lazily_builds_default_repository(monkeypatch: object) -> None:
    """The production application initializes its DynamoDB adapter on first use."""
    typed_monkeypatch = monkeypatch

    repository = FakePlanRepository()
    typed_monkeypatch.setattr(
        "study_planner_api.main.repository_factory",
        lambda env: lambda: repository,
    )
    with TestClient(create_app(), headers=LEARNER_HEADERS) as default_client:
        response = default_client.post(
            "/plans",
            json={
                "subject_id": "aws-bedrock-agentcore",
                "goal": "Deploy a working agent on AgentCore Runtime",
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
    assert [(a["sequence"], a["topic_id"]) for a in body["activities"]] == [
        (1, "agent-fundamentals"),
        (2, "foundry-projects"),
        (3, "azure-openai-models"),
        (4, "foundry-agent-service"),
        (5, "tools-and-connectors"),
        (6, "evaluation-and-tracing"),
    ]


VALID_REQUEST = {
    "subject_id": "aws-bedrock-agentcore",
    "goal": "Deploy a working agent on AgentCore Runtime",
    "weekly_minutes": 300,
    "target_weeks": 8,
}


def test_agent_failure_still_creates_a_labelled_baseline_plan(client: TestClient) -> None:
    response = client.post("/plans", json={**VALID_REQUEST, "goal": "Learn #fail-agent"})

    assert response.status_code == 201
    body = response.json()
    assert [a["topic_id"] for a in body["activities"]][0] == "agent-fundamentals"
    assert all(a["explanation"] is None for a in body["activities"])
    assert all(a["suggested_minutes"] is None for a in body["activities"])
    assert body["generation"]["source"] == "baseline"
    assert body["generation"]["fallback_reason"] == "model_error"
    assert body["generation"]["input_tokens"] is None


def test_goal_is_limited_to_500_characters(client: TestClient) -> None:
    assert client.post("/plans", json={**VALID_REQUEST, "goal": "g" * 500}).status_code == 201
    assert client.post("/plans", json={**VALID_REQUEST, "goal": "g" * 501}).status_code == 422


def test_invalid_provider_configuration_stops_the_application(monkeypatch: object) -> None:
    typed_monkeypatch = monkeypatch
    typed_monkeypatch.setenv("MODEL_PROVIDER", "openai")

    with pytest.raises(ProviderConfigurationError, match="MODEL_PROVIDER must be one of"):
        create_app(ConflictingFreeRepository())


class ConflictingFreeRepository:
    def create(self, plan: StudyPlan) -> None:
        return None

    def get(self, plan_id: str) -> StudyPlan | None:
        return None


def test_a_plan_cites_course_material_and_restores_its_sources(repository: Any) -> None:
    """AC-02/03: citations carry the source details and survive a reload of the plan."""
    retriever = FakeRetriever([chunk("chunk-runtime", "Runtime")])
    app = create_app(repository, tracer_provider=None, course_material=material_service(retriever))
    with TestClient(app, headers=LEARNER_HEADERS) as material_client:
        created = material_client.post(
            "/plans",
            json={
                "subject_id": "aws-bedrock-agentcore",
                "goal": "Deploy a working agent on AgentCore Runtime",
                "weekly_minutes": 300,
                "target_weeks": 8,
            },
        ).json()
        restored = material_client.get(f"/plans/{created['plan_id']}").json()

    expected = {
        "chunk_id": "chunk-runtime",
        "source_id": "source-runtime",
        "title": "Runtime",
        "official_url": "https://docs.example.com/runtime",
        "version": "2026-11",
    }
    assert all(a["citations"] == [expected] for a in created["activities"])
    assert restored == created
    assert retriever.calls == [
        ("Deploy a working agent on AgentCore Runtime", "aws-bedrock-agentcore", 5)
    ]
