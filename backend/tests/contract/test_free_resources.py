"""Slice 5f API contract: free resources for a topic (AC-01, AC-06 to AC-08)."""

from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from study_planner_api.local_course_material import LocalRetriever
from study_planner_api.main import create_app
from study_planner_api.resources import InMemoryQuota
from study_planner_api.tool_gateway import LocalToolGateway, ToolUnavailableError
from tests.doubles import (
    LEARNER_HEADERS,
    FakePlanRepository,
    FakeStudyLogRepository,
    material_service,
)

REQUEST = {
    "subject_id": "aws-bedrock-agentcore",
    "goal": "Deploy my agent to AgentCore Runtime",
    "weekly_minutes": 300,
    "target_weeks": 4,
}


class CountingTools(LocalToolGateway):
    """The offline tools port, counting resource searches and optionally failing them all."""

    def __init__(self, tmp_path: Any, down: bool = False) -> None:
        super().__init__(["aws-bedrock-agentcore", "azure-ai-foundry"], LocalRetriever(tmp_path))
        self.resource_calls = 0
        self.down = down

    def call_app_only(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.resource_calls += 1
        if self.down:
            raise ToolUnavailableError(tool)
        return super().call_app_only(tool, arguments)


@pytest.fixture
def repository() -> FakePlanRepository:
    return FakePlanRepository()


@pytest.fixture
def tools(tmp_path: Any) -> CountingTools:
    return CountingTools(tmp_path)


@pytest.fixture
def client(repository: FakePlanRepository, tools: CountingTools) -> Iterator[TestClient]:
    yield from _client(repository, tools)


def _client(repository: FakePlanRepository, tools: Any, quota: Any = None) -> Iterator[TestClient]:
    from tests.conftest import TEST_PROVIDER

    app = create_app(
        repository,
        tracer_provider=TEST_PROVIDER,
        course_material=material_service(),
        tools=tools,
        study_logs=FakeStudyLogRepository(),
        resource_quota=quota or InMemoryQuota(80),
    )
    with TestClient(app, headers=LEARNER_HEADERS) as test_client:
        yield test_client


def plan(client: TestClient, **changes: Any) -> dict[str, Any]:
    response = client.post("/plans", json={**REQUEST, **changes})
    assert response.status_code == 201, response.text
    return dict(response.json())


def find(client: TestClient, plan_id: str, topic: str = "agent-fundamentals") -> Any:
    return client.post(f"/plans/{plan_id}/topics/{topic}/resources")


def test_a_topic_gets_free_resources_with_links_built_by_code(client: TestClient) -> None:
    created = plan(client)

    response = find(client, created["plan_id"])

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["topic_id"] == "agent-fundamentals"
    assert [p["kind"] for p in body["picks"]] == ["video", "book", "article"]
    video = body["picks"][0]
    assert video["url"] == "https://www.youtube.com/watch?v=sample00001"
    assert video["title"] == "Agent Fundamentals AWS Bedrock AgentCore explained"
    assert video["source"] == "Sample Channel"
    assert video["reason"]
    assert body["source"] == "agent" and body["fallback_reason"] is None
    assert body["missing"] == [] and body["videos"] == "ok"
    assert body["model_id"] == "deterministic-resources-v1"
    assert body["cost_usd"] is None


def test_the_second_request_returns_the_stored_picks_with_no_search(
    client: TestClient, tools: CountingTools
) -> None:
    created = plan(client)
    first = find(client, created["plan_id"]).json()
    calls = tools.resource_calls

    second = find(client, created["plan_id"]).json()

    assert second == first
    assert tools.resource_calls == calls


def test_picks_older_than_30_days_are_found_again(
    client: TestClient, repository: FakePlanRepository, tools: CountingTools
) -> None:
    created = plan(client)
    find(client, created["plan_id"])
    stored = repository.plans[created["plan_id"]]
    old = replace(stored.resources[0], found_at="2026-01-01T00:00:00.000Z")
    repository.plans[created["plan_id"]] = replace(stored, resources=(old,))
    calls = tools.resource_calls

    again = find(client, created["plan_id"]).json()

    assert tools.resource_calls > calls
    assert again["found_at"] != "2026-01-01T00:00:00.000Z"


def test_the_plan_and_its_versions_carry_the_stored_resources(client: TestClient) -> None:
    created = plan(client)
    found = find(client, created["plan_id"]).json()

    read = client.get(f"/plans/{created['plan_id']}").json()
    revised = client.post(
        f"/plans/{created['plan_id']}/revisions",
        json={"expected_version": 1, "weekly_minutes": 120},
    ).json()
    first = client.get(f"/plans/{created['plan_id']}/versions/1").json()

    for body in (read, revised, first):
        topic = next(a for a in body["activities"] if a["topic_id"] == "agent-fundamentals")
        assert topic["resources"] == found
        others = [
            a["resources"] for a in body["activities"] if a["topic_id"] != "agent-fundamentals"
        ]
        assert others == [None] * len(others)


def test_another_learner_or_a_topic_off_the_plan_is_not_found(client: TestClient) -> None:
    created = plan(client)

    stranger = client.post(
        f"/plans/{created['plan_id']}/topics/agent-fundamentals/resources",
        headers={"X-Learner-Id": str(uuid4())},
    )
    off_plan = find(client, created["plan_id"], "agentcore-memory")

    assert stranger.status_code == 404
    assert off_plan.status_code == 404


def test_every_search_failing_gives_503_and_stores_nothing(
    repository: FakePlanRepository, tmp_path: Any
) -> None:
    tools = CountingTools(tmp_path, down=True)
    for client in _client(repository, tools):
        created = plan(client)
        response = find(client, created["plan_id"])

    assert response.status_code == 503
    assert response.json()["detail"] == "Free resources are unavailable right now."
    assert repository.plans[created["plan_id"]].resources == ()


def test_youtube_rests_after_the_daily_limit(repository: FakePlanRepository, tmp_path: Any) -> None:
    tools = CountingTools(tmp_path)
    for client in _client(repository, tools, InMemoryQuota(0)):
        created = plan(client)
        body = find(client, created["plan_id"]).json()

    assert body["videos"] == "resting"
    assert [p["kind"] for p in body["picks"]] == ["book", "article", "course"]
    assert tools.youtube.searches == 0


def test_a_generated_plan_gets_resources_for_its_own_topics(client: TestClient) -> None:
    created = plan(client, subject_id=None, subject_name="Sourdough baking", goal="Bake bread")

    body = find(client, created["plan_id"], "foundations").json()

    assert body["picks"][0]["title"] == "Foundations of Sourdough baking Sourdough baking explained"


def test_picks_with_an_unreadable_date_are_found_again(
    client: TestClient, repository: FakePlanRepository, tools: CountingTools
) -> None:
    created = plan(client)
    find(client, created["plan_id"])
    stored = repository.plans[created["plan_id"]]
    broken = replace(stored.resources[0], found_at="not a date")
    repository.plans[created["plan_id"]] = replace(stored, resources=(broken,))
    calls = tools.resource_calls

    find(client, created["plan_id"])

    assert tools.resource_calls > calls


def test_no_results_at_all_are_shown_but_not_stored(
    repository: FakePlanRepository, tmp_path: Any
) -> None:
    class Empty(CountingTools):
        def call_app_only(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
            return {"items": []} if tool == "youtube_search" else {"results": []}

    for client in _client(repository, Empty(tmp_path)):
        created = plan(client, subject_id=None, subject_name="Sourdough baking", goal="Bake")
        body = find(client, created["plan_id"], "foundations").json()

    assert body["picks"] == []
    assert repository.plans[created["plan_id"]].resources == ()


def test_a_plan_deleted_meanwhile_is_not_found(tmp_path: Any) -> None:
    from study_planner_api.repository import PlanNotFoundError

    class Vanishing(FakePlanRepository):
        def put_resources(self, plan_id: str, learner_id: str, resources: Any) -> None:
            raise PlanNotFoundError(plan_id)

    for client in _client(Vanishing(), CountingTools(tmp_path)):
        created = plan(client)
        response = find(client, created["plan_id"])

    assert response.status_code == 404


def test_bedrock_picks_are_priced_with_the_plan_s_model(
    repository: FakePlanRepository, tmp_path: Any
) -> None:
    import threading

    from study_planner_api.fake_chooser import FakeActivityChooser
    from study_planner_api.fake_drafter import FakeStudyLogDrafter
    from study_planner_api.fake_explainer import FakePlanExplainer
    from study_planner_api.providers import ModelAgents
    from study_planner_api.resources import (
        DeterministicResourcePicker,
        PickerResult,
        PickRequest,
    )
    from tests.conftest import TEST_PROVIDER

    class Billed(DeterministicResourcePicker):
        provider = "bedrock"

        def pick(self, request: PickRequest, cancel: threading.Event) -> PickerResult:
            result = super().pick(request, cancel)
            return PickerResult(result.choices, 1_000_000, 0)

    class Agents:
        def for_model(self, model_id: str) -> ModelAgents:
            return ModelAgents(
                FakePlanExplainer(),
                FakeActivityChooser(),
                FakeStudyLogDrafter(),
                resources=Billed(),
            )

    app = create_app(
        repository,
        tracer_provider=TEST_PROVIDER,
        course_material=material_service(),
        tools=CountingTools(tmp_path),
        study_logs=FakeStudyLogRepository(),
        resource_quota=InMemoryQuota(80),
        agents=Agents(),
    )
    with TestClient(app, headers=LEARNER_HEADERS) as client:
        created = plan(client, model_id="deepseek.v3.2")
        body = find(client, created["plan_id"]).json()

    assert body["cost_usd"] == 0.62  # 1M input tokens at DeepSeek v3.2's $0.62 per million


def test_the_youtube_count_lives_in_the_plan_table_by_default(
    monkeypatch: pytest.MonkeyPatch, repository: FakePlanRepository, tmp_path: Any
) -> None:
    import study_planner_api.main as main_module
    from tests.conftest import TEST_PROVIDER

    built: list[Any] = []

    class Recorded(InMemoryQuota):
        def __init__(self, table: Any, limit: int) -> None:
            super().__init__(limit)
            built.append(limit)

    monkeypatch.setattr(main_module, "DynamoDBQuota", Recorded)
    monkeypatch.setattr(main_module, "table_factory", lambda env: lambda: "table")
    app = create_app(
        repository,
        tracer_provider=TEST_PROVIDER,
        course_material=material_service(),
        tools=CountingTools(tmp_path),
        study_logs=FakeStudyLogRepository(),
    )
    with TestClient(app, headers=LEARNER_HEADERS) as client:
        created = plan(client)
        find(client, created["plan_id"])
        find(client, created["plan_id"], "strands-fundamentals")

    assert built == [80]
