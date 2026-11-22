"""Slice 5a API contract: recent AWS updates on plans and revisions, tools failures (AC-03/04)."""

from typing import Any

from fastapi.testclient import TestClient

from study_planner_api.main import create_app
from study_planner_api.tool_gateway import ToolUnavailableError
from tests.doubles import LEARNER_HEADERS, FakePlanRepository, material_service

REQUEST = {
    "subject_id": "aws-bedrock-agentcore",
    "goal": "Ship an agent with memory",
    "weekly_minutes": 300,
    "target_weeks": 8,
}


def test_a_plan_shows_the_recent_update_the_agent_attached(client: TestClient) -> None:
    body = client.post("/plans", json=REQUEST).json()

    (update,) = body["activities"][0]["updates"]
    assert set(update) == {"update_id", "title", "url", "published"}
    assert update["update_id"].startswith("upd-")
    assert update["url"].startswith("https://aws.amazon.com/about-aws/whats-new/sample/")
    assert all(activity["updates"] == [] for activity in body["activities"][1:])
    assert client.get(f"/plans/{body['plan_id']}").json()["activities"] == body["activities"]


def test_a_revision_keeps_frozen_updates_and_looks_up_new_ones(client: TestClient) -> None:
    plan = client.post("/plans", json=REQUEST).json()
    pid = plan["plan_id"]
    client.put(f"/plans/{pid}/progress/agent-fundamentals", json={"status": "done"})

    revised = client.post(
        f"/plans/{pid}/revisions", json={"expected_version": 1, "weekly_minutes": 120}
    ).json()

    assert revised["activities"][0]["updates"] == plan["activities"][0]["updates"]
    assert len(revised["activities"][1]["updates"]) == 1


class BrokenTools:
    def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        raise ToolUnavailableError("gateway down")


def test_unavailable_updates_do_not_stop_a_plan(tracer_provider: Any) -> None:
    app = create_app(
        FakePlanRepository(),
        tracer_provider=tracer_provider,
        course_material=material_service(),
        tools=BrokenTools(),
    )
    with TestClient(app, headers=LEARNER_HEADERS) as client:
        body = client.post("/plans", json=REQUEST).json()

    assert body["generation"]["source"] == "agent"
    assert all(activity["updates"] == [] for activity in body["activities"])


class GatewayDownRetriever:
    def search(self, query: str, subject_id: str, limit: int) -> list[Any]:
        raise ToolUnavailableError("gateway down")


def test_admin_search_says_when_the_tool_gateway_is_down(tracer_provider: Any) -> None:
    app = create_app(
        FakePlanRepository(),
        tracer_provider=tracer_provider,
        course_material=material_service(GatewayDownRetriever()),
        admin_token="t" * 32,
    )
    with TestClient(app) as client:
        response = client.post(
            "/admin/subjects/aws-bedrock-agentcore/search",
            json={"query": "runtime", "limit": 3},
            headers={"Authorization": "Bearer " + "t" * 32},
        )

    assert response.status_code == 503
    assert response.json() == {"detail": "Course material search is unavailable"}


def test_without_injected_tools_the_configured_ones_are_built_once(
    repository: FakePlanRepository, tracer_provider: Any
) -> None:
    app = create_app(
        repository, tracer_provider=tracer_provider, course_material=material_service()
    )
    with TestClient(app, headers=LEARNER_HEADERS) as client:
        client.post("/plans", json=REQUEST)
        first = app.state.tools
        client.post("/plans", json=REQUEST)

    assert app.state.tools is first


def test_course_search_and_updates_share_one_tool_gateway(
    monkeypatch: Any, tracer_provider: Any
) -> None:
    """One client means one tools/list per process, not one per use (found in the cloud run)."""
    captured: dict[str, Any] = {}

    def factory(env: Any, make_table: Any, make_tools: Any) -> Any:
        captured["make_tools"] = make_tools
        return material_service

    monkeypatch.setattr("study_planner_api.main.course_material_factory", factory)
    app = create_app(FakePlanRepository(), tracer_provider=tracer_provider)
    with TestClient(app, headers=LEARNER_HEADERS) as client:
        client.post("/plans", json=REQUEST)

    assert captured["make_tools"]() is app.state.tools
