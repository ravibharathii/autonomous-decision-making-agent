"""Slice 5e API contract: a typed subject gets a generated, checked curriculum (AC-01 to AC-07)."""

import logging
import threading
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.curriculum_generator import (
    DeterministicCurriculumGenerator,
    GenerationRequest,
    GeneratorResult,
)
from study_planner_api.fake_chooser import FakeActivityChooser
from study_planner_api.fake_drafter import FakeStudyLogDrafter
from study_planner_api.fake_explainer import FakePlanExplainer
from study_planner_api.focus import KeywordFocusPicker
from study_planner_api.main import create_app
from study_planner_api.providers import ModelAgents
from tests.doubles import (
    LEARNER_HEADERS,
    FakePlanRepository,
    FakeStudyLogRepository,
    material_service,
)

REQUEST = {
    "subject_name": "Kubernetes operators",
    "goal": "Do some practice projects",
    "weekly_minutes": 300,
    "target_weeks": 4,
}
FAILED = "We could not build a curriculum for this subject. Try rephrasing it."


class Counting(DeterministicCurriculumGenerator):
    """The deterministic generator, counting calls and optionally failing or billing."""

    def __init__(self, error: Exception | None = None, billed: bool = False) -> None:
        self.calls = 0
        self.error = error
        if billed:
            self.provider = "bedrock"

    def generate(self, request: GenerationRequest, cancel: threading.Event) -> GeneratorResult:
        self.calls += 1
        if self.error:
            raise self.error
        result = super().generate(request, cancel)
        return GeneratorResult(result.proposal, 600, 500)


class Billed(FakePlanExplainer):
    provider = "bedrock"

    def explain(self, *args: Any, **kwargs: Any) -> Any:
        result = super().explain(*args, **kwargs)
        return type(result)(**{**result.__dict__, "input_tokens": 1_000, "output_tokens": 1_000})


class Agents:
    def __init__(self, generator: Counting, explainer: Any = None) -> None:
        self.generator = generator
        self.explainer = explainer or FakePlanExplainer()

    def for_model(self, model_id: str) -> ModelAgents:
        return ModelAgents(
            self.explainer,
            FakeActivityChooser(),
            FakeStudyLogDrafter(),
            KeywordFocusPicker(),
            self.generator,
        )


@pytest.fixture
def generator() -> Counting:
    return Counting()


@pytest.fixture
def repository() -> FakePlanRepository:
    return FakePlanRepository()


@pytest.fixture
def client(generator: Counting, repository: FakePlanRepository) -> Iterator[TestClient]:
    yield from _client(Agents(generator), repository)


def _client(agents: Agents, repository: FakePlanRepository) -> Iterator[TestClient]:
    from tests.conftest import TEST_PROVIDER

    app = create_app(
        repository,
        tracer_provider=TEST_PROVIDER,
        course_material=material_service(),
        study_logs=FakeStudyLogRepository(),
        agents=agents,
    )
    with TestClient(app, headers=LEARNER_HEADERS) as test_client:
        yield test_client


def create(client: TestClient, **changes: Any) -> dict[str, Any]:
    response = client.post("/plans", json={**REQUEST, **changes})
    assert response.status_code == 201, response.text
    return dict(response.json())


# --- AC-01 ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        {**REQUEST, "subject_id": "aws-bedrock-agentcore"},
        {k: v for k, v in REQUEST.items() if k != "subject_name"},
    ],
)
def test_exactly_one_of_subject_id_and_subject_name(
    client: TestClient, generator: Counting, body: dict[str, Any]
) -> None:
    response = client.post("/plans", json=body)

    assert response.status_code == 422
    assert generator.calls == 0


@pytest.mark.parametrize("name", ["K", "x" * 81, "<script>", "@someone", "a/b"])
def test_a_subject_outside_the_input_rules_is_refused_with_no_model_call(
    client: TestClient, generator: Counting, name: str
) -> None:
    response = client.post("/plans", json={**REQUEST, "subject_name": name})

    assert response.status_code == 422
    assert generator.calls == 0


def test_a_typed_curated_name_uses_the_curated_curriculum(
    client: TestClient, generator: Counting
) -> None:
    plan = create(client, subject_name="aws bedrock agentcore", goal="Learn AgentCore Gateway")

    assert plan["subject_id"] == "aws-bedrock-agentcore"
    assert plan["curriculum"] == {
        "source": "curated",
        "subject_name": "AWS Bedrock AgentCore",
        "generator_model": None,
        "method": None,
        "attempts": None,
    }
    assert generator.calls == 0


# --- AC-02 to AC-04 ---------------------------------------------------------------------------


def test_a_typed_subject_gets_a_generated_labelled_plan(
    client: TestClient, spans: InMemorySpanExporter
) -> None:
    plan = create(client)

    assert plan["subject_id"].startswith("generated-")
    assert plan["curriculum"] == {
        "source": "generated",
        "subject_name": "Kubernetes operators",
        "generator_model": "deterministic-curriculum-v1",
        "method": "deterministic",
        "attempts": 1,
    }
    assert [a["topic_id"] for a in plan["activities"]] == [
        "foundations",
        "core-concepts",
        "tools-and-techniques",
        "practice-projects",
    ]
    assert plan["focus"]["topic_id"] == "practice-projects"
    assert plan["subject_topic_count"] == 5
    assert plan["topics"][0]["title"] == "Foundations of Kubernetes operators"
    assert all(not a["citations"] and not a["updates"] for a in plan["activities"])
    assert plan["generation"]["prompt_version"] == "plan_explainer_generated_v1"
    assert plan["generation"]["searches"] == 0
    names = [s.name for s in spans.get_finished_spans()]
    assert names.index("curriculum.generate") < names.index("focus.pick")
    assert "retrieval.search" not in names and "updates.lookup" not in names


def test_get_returns_the_curriculum_for_every_version(client: TestClient) -> None:
    plan = create(client)

    read = client.get(f"/plans/{plan['plan_id']}").json()
    first = client.get(f"/plans/{plan['plan_id']}/versions/1").json()

    assert read["curriculum"] == plan["curriculum"] == first["curriculum"]
    assert read["topics"] == plan["topics"]


def test_an_invalid_first_proposal_is_retried(client: TestClient) -> None:
    plan = create(client, goal="Practice projects #bad-curriculum")

    assert plan["curriculum"]["attempts"] == 2


@pytest.mark.parametrize(
    "generator", [Counting(), Counting(error=RuntimeError("throttled"))], ids=["invalid", "error"]
)
def test_no_valid_curriculum_gives_422_and_stores_nothing(
    generator: Counting, repository: FakePlanRepository
) -> None:
    for client in _client(Agents(generator), repository):
        response = client.post("/plans", json={**REQUEST, "goal": "Learn #no-curriculum"})

    assert response.status_code == 422
    assert response.json()["detail"] == FAILED
    assert repository.plans == {}


def test_the_plan_cost_includes_the_generation_tokens(repository: FakePlanRepository) -> None:
    generator = Counting(billed=True)
    for client in _client(Agents(generator, Billed()), repository):
        plan = create(client, model_id="deepseek.v3.2")

    stored = next(iter(repository.plans.values()))
    assert stored.curriculum is not None
    assert stored.curriculum.cost_micro_usd is not None and stored.curriculum.cost_micro_usd > 0
    with_generation = plan["generation"]["cost_usd"]
    for client in _client(Agents(Counting(billed=True), Billed()), FakePlanRepository()):
        curated = create(
            client, subject_name=None, subject_id="azure-ai-foundry", model_id="deepseek.v3.2"
        )
    assert with_generation > curated["generation"]["cost_usd"]


def test_logs_never_hold_the_subject(client: TestClient, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="study_planner_api"):
        create(client, subject_name="Zebra husbandry")

    assert caplog.records
    assert not any("Zebra" in record.getMessage() for record in caplog.records)


# --- AC-05 ------------------------------------------------------------------------------------


def test_a_new_goal_picks_a_new_path_through_the_stored_topics(
    client: TestClient, generator: Counting
) -> None:
    plan = create(client)
    plan_id = plan["plan_id"]
    client.put(f"/plans/{plan_id}/progress/foundations", json={"status": "done"})

    revised = client.post(
        f"/plans/{plan_id}/revisions",
        json={"expected_version": 1, "goal": "Just the core concepts"},
    )

    assert revised.status_code == 201, revised.text
    body = revised.json()
    assert [a["topic_id"] for a in body["activities"]] == ["foundations", "core-concepts"]
    assert body["what_changed"]["topics_removed"] == ["tools-and-techniques", "practice-projects"]
    assert body["curriculum"] == plan["curriculum"]
    assert body["generation"]["prompt_version"] == "plan_explainer_generated_v1"
    assert generator.calls == 1  # never regenerated (D9)


def test_minutes_only_revisions_keep_the_generated_path(client: TestClient) -> None:
    plan = create(client)

    revised = client.post(
        f"/plans/{plan['plan_id']}/revisions", json={"expected_version": 1, "weekly_minutes": 120}
    ).json()

    assert [a["topic_id"] for a in revised["activities"]] == [
        a["topic_id"] for a in plan["activities"]
    ]


@pytest.mark.parametrize(
    "subject", [{"subject_name": "Rust"}, {"subject_id": "aws-bedrock-agentcore"}]
)
def test_a_revision_cannot_change_the_subject(client: TestClient, subject: dict[str, str]) -> None:
    plan = create(client)

    response = client.post(
        f"/plans/{plan['plan_id']}/revisions",
        json={"expected_version": 1, "weekly_minutes": 120, **subject},
    )

    assert response.status_code == 422
    assert "subject" in response.text


def test_next_activity_and_study_log_read_the_stored_topics(client: TestClient) -> None:
    plan = create(client)
    plan_id = plan["plan_id"]

    suggestion = client.post(f"/plans/{plan_id}/next-activity").json()
    log = client.post(f"/plans/{plan_id}/study-logs", json={})

    assert suggestion["topic_id"] == "foundations"
    assert suggestion["title"] == "Foundations of Kubernetes operators"
    assert log.status_code == 201, log.text
    assert "Kubernetes operators" in log.json()["body"]
