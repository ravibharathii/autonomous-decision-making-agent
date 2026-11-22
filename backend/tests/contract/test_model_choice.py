"""Slice 5c API contract: the model dropdown, a plan on its model, and its cost (AC-04 to AC-06)."""

from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from study_planner_api.fake_chooser import FakeActivityChooser
from study_planner_api.fake_drafter import FakeStudyLogDrafter
from study_planner_api.fake_explainer import FakePlanExplainer
from study_planner_api.main import create_app
from study_planner_api.providers import ModelAgents
from tests.doubles import (
    LEARNER_HEADERS,
    FakePlanRepository,
    FakeStudyLogRepository,
    material_service,
)

REQUEST = {
    "subject_id": "aws-bedrock-agentcore",
    "goal": "Ship an agent",
    "weekly_minutes": 300,
    "target_weeks": 8,
}
HAIKU = "us.anthropic.claude-haiku-4-5-20251001-v1:0"


class Billed(FakePlanExplainer):
    """The fake explainer, reporting Bedrock-like usage so the plan has a cost."""

    provider = "bedrock"

    def explain(self, *args: Any, **kwargs: Any) -> Any:
        result = super().explain(*args, **kwargs)
        return type(result)(**{**result.__dict__, "input_tokens": 7_700, "output_tokens": 1_000})


class Recording:
    """An agent factory that records which model each request asked for."""

    def __init__(self) -> None:
        self.asked: list[str] = []

    def for_model(self, model_id: str) -> ModelAgents:
        self.asked.append(model_id)
        return ModelAgents(Billed(), FakeActivityChooser(), FakeStudyLogDrafter())


@pytest.fixture
def agents() -> Recording:
    return Recording()


@pytest.fixture
def client(agents: Recording) -> Iterator[TestClient]:
    from tests.conftest import TEST_PROVIDER

    app = create_app(
        FakePlanRepository(),
        tracer_provider=TEST_PROVIDER,
        course_material=material_service(),
        study_logs=FakeStudyLogRepository(),
        agents=agents,
    )
    with TestClient(app, headers=LEARNER_HEADERS) as test_client:
        yield test_client


def test_models_are_listed_most_expensive_first_with_open_weights(client: TestClient) -> None:
    body = client.get("/models").json()

    labels = [model["label"] for model in body["models"]]
    assert labels == [
        "Claude Haiku 4.5",
        "Kimi K2.5",
        "DeepSeek v3.2",
        "Mistral Large 3",
        "Nova 2 Lite",
        "Qwen3 235B",
        "gpt-oss-120b",
    ]
    first = body["models"][0]
    assert first == {
        "model_id": HAIKU,
        "label": "Claude Haiku 4.5",
        "provider": "Anthropic",
        "open_weights": False,
        "default": True,
        "input_per_million": 1.1,
        "output_per_million": 5.5,
        "estimated_plan_cost_usd": 0.0143,
    }
    assert sum(model["open_weights"] for model in body["models"]) == 5
    assert body["prices_as_of"] == "2026-11-22"
    assert body["runs_on"] == "fake"


def test_a_plan_runs_on_the_chosen_model_and_shows_its_cost(
    client: TestClient, agents: Recording
) -> None:
    response = client.post("/plans", json={**REQUEST, "model_id": "deepseek.v3.2"})

    assert response.status_code == 201
    plan = response.json()
    assert plan["model_id"] == "deepseek.v3.2"
    assert set(agents.asked) == {"deepseek.v3.2"}  # focus picker and explainer (Slice 5d)
    assert plan["generation"]["cost_usd"] == 0.006624  # 7,700 x 0.62 + 1,000 x 1.85
    assert plan["generation"]["price_as_of"] == "2026-11-22"
    assert client.get(f"/plans/{plan['plan_id']}").json()["model_id"] == "deepseek.v3.2"


def test_the_default_model_and_an_unknown_model(client: TestClient, agents: Recording) -> None:
    default = client.post("/plans", json=REQUEST)
    unknown = client.post("/plans", json={**REQUEST, "model_id": "anthropic.claude-sonnet-4-6"})

    assert default.json()["model_id"] == HAIKU
    assert unknown.status_code == 422
    assert set(agents.asked) == {HAIKU}


def test_every_later_agent_call_uses_the_plan_s_model(
    client: TestClient, agents: Recording
) -> None:
    plan = client.post("/plans", json={**REQUEST, "model_id": "qwen.qwen3-235b-a22b-2507-v1:0"})
    plan_id = plan.json()["plan_id"]

    client.post(f"/plans/{plan_id}/next-activity")
    revised = client.post(
        f"/plans/{plan_id}/revisions", json={"expected_version": 1, "weekly_minutes": 120}
    )
    client.post(f"/plans/{plan_id}/study-logs", json={})

    assert set(agents.asked) == {"qwen.qwen3-235b-a22b-2507-v1:0"}
    assert len(agents.asked) == 5  # focus + plan, next activity, revision, study log
    assert revised.json()["model_id"] == "qwen.qwen3-235b-a22b-2507-v1:0"
    assert revised.json()["generation"]["cost_usd"] is not None


def test_a_plan_from_before_model_choice_runs_on_the_default(
    client: TestClient, agents: Recording
) -> None:
    plan_id = client.post("/plans", json=REQUEST).json()["plan_id"]
    repository = client.app.state.repository  # type: ignore[attr-defined]
    from dataclasses import replace

    repository.plans[plan_id] = replace(repository.plans[plan_id], model_id=None)
    agents.asked.clear()

    client.post(f"/plans/{plan_id}/next-activity")

    assert set(agents.asked) == {HAIKU}
    assert client.get(f"/plans/{plan_id}").json()["model_id"] is None


def test_only_bedrock_runs_are_priced(tmp_path: Any) -> None:
    from tests.conftest import TEST_PROVIDER

    app = create_app(
        FakePlanRepository(), tracer_provider=TEST_PROVIDER, course_material=material_service()
    )
    with TestClient(app, headers=LEARNER_HEADERS) as client:
        plan = client.post("/plans", json={**REQUEST, "model_id": "deepseek.v3.2"}).json()

    assert plan["model_id"] == "deepseek.v3.2"
    assert plan["generation"]["provider"] == "fake"
    assert plan["generation"]["cost_usd"] is None
