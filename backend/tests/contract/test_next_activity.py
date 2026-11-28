"""Slice 4b API contract: next activity, reactions, memory and forget me (AC-01 to AC-09)."""

import logging
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.learner_memory import Forgotten, InProcessLearnerMemory, MemoryEvent
from study_planner_api.main import create_app
from tests.doubles import LEARNER_HEADERS, LEARNER_ID, FakePlanRepository, material_service

REQUEST = {
    "subject_id": "aws-bedrock-agentcore",
    "goal": "Deploy a working agent on AgentCore Runtime",  # Slice 5d: the five-topic path
    "weekly_minutes": 300,
    "target_weeks": 8,
}
OTHER_ID = str(uuid4())
OTHER = {"X-Learner-Id": OTHER_ID}
TOPICS = [
    "agent-fundamentals",
    "strands-fundamentals",
    "bedrock-models",
    "tools-and-mcp",
    "agentcore-runtime",
]


def create(client: TestClient, goal: str = REQUEST["goal"], **headers: str) -> str:  # type: ignore[assignment]
    response = client.post("/plans", json={**REQUEST, "goal": goal}, headers=headers or None)
    assert response.status_code == 201
    return str(response.json()["plan_id"])


def suggest(client: TestClient, plan_id: str, **headers: str) -> dict[str, Any]:
    response = client.post(f"/plans/{plan_id}/next-activity", headers=headers or None)
    assert response.status_code == 200, response.text
    return dict(response.json())


def react(client: TestClient, plan_id: str, **body: Any) -> Any:
    payload = {"topic_id": TOPICS[0], "reaction": "too_hard", **body}
    return client.post(f"/plans/{plan_id}/next-activity/feedback", json=payload)


def test_the_next_activity_is_one_allowed_topic_with_a_reason(
    client: TestClient, memory: InProcessLearnerMemory
) -> None:
    plan_id = create(client)
    client.put(f"/plans/{plan_id}/progress/{TOPICS[0]}", json={"status": "done"})

    body = suggest(client, plan_id)

    assert body["plan_complete"] is False
    assert (body["topic_id"], body["title"]) == (TOPICS[1], "Strands Fundamentals")
    assert (body["source"], body["fallback_reason"]) == ("agent", None)
    assert body["reason"].startswith("Strands Fundamentals is your next step")
    assert 1 <= body["minutes"] <= REQUEST["weekly_minutes"]
    assert body["memory_records_used"] == 0
    assert body["memory_status"] == "ok"
    assert (body["provider"], body["model_id"], body["prompt_version"]) == (
        "fake",
        "fake-chooser-v1",
        "next_activity_v1",
    )
    events = memory._events[LEARNER_ID][plan_id]
    assert events == [
        MemoryEvent(
            "ASSISTANT",
            f"Suggested next activity: Strands Fundamentals, {body['minutes']} minutes. "
            f"Reason: {body['reason']}",
        )
    ]


def test_a_finished_plan_is_complete(client: TestClient, memory: InProcessLearnerMemory) -> None:
    plan_id = create(client)
    for topic in TOPICS:
        client.put(f"/plans/{plan_id}/progress/{topic}", json={"status": "done"})

    body = suggest(client, plan_id)

    assert body["plan_complete"] is True
    assert body["topic_id"] is None and body["source"] == "rules"
    assert LEARNER_ID not in memory._events


@pytest.mark.parametrize(
    ("goal", "reason"),
    [("Ship it #break-rules", "rule_violation"), ("x #fail-agent", "model_error")],
)
def test_a_choice_that_cannot_be_used_falls_back(
    client: TestClient, goal: str, reason: str
) -> None:
    plan_id = create(client, goal=goal)

    body = suggest(client, plan_id)

    assert (body["source"], body["fallback_reason"]) == ("fallback", reason)
    assert body["topic_id"] == TOPICS[0]


def test_suggestions_need_the_owner(client: TestClient) -> None:
    plan_id = create(client)

    assert client.post(f"/plans/{plan_id}/next-activity", headers=OTHER).status_code == 404
    assert client.post(f"/plans/{uuid4()}/next-activity").status_code == 404
    del client.headers["X-Learner-Id"]
    response = client.post(f"/plans/{plan_id}/next-activity")
    assert response.status_code == 400


def test_a_reaction_is_remembered_and_shapes_the_next_suggestion(
    client: TestClient, memory: InProcessLearnerMemory
) -> None:
    plan_id = create(client)

    response = react(client, plan_id, note="Too much theory at once")

    assert response.status_code == 200
    assert response.json() == {"remembered": True}
    text = (
        "My reaction to your suggestion of Agent Fundamentals: too hard for me right now. "
        "Note: Too much theory at once"
    )
    assert memory._events[LEARNER_ID][plan_id] == [MemoryEvent("USER", text)]
    body = suggest(client, plan_id)
    assert body["memory_records_used"] == 1
    assert "Too much theory at once" in body["reason"]


@pytest.mark.parametrize(
    ("reaction", "phrase"),
    [("good", "a good pick for me"), ("not_now", "not now")],
)
def test_each_reaction_has_its_own_words(
    client: TestClient, memory: InProcessLearnerMemory, reaction: str, phrase: str
) -> None:
    plan_id = create(client)

    react(client, plan_id, reaction=reaction)

    (event,) = memory._events[LEARNER_ID][plan_id]
    assert event.text == f"My reaction to your suggestion of Agent Fundamentals: {phrase}."


def test_memory_is_kept_per_learner(client: TestClient) -> None:
    mine = create(client)
    react(client, mine, note="Prefers videos")
    theirs = create(client, **OTHER)

    assert suggest(client, theirs, **OTHER)["memory_records_used"] == 0
    assert suggest(client, mine)["memory_records_used"] == 1


@pytest.mark.parametrize(
    "body",
    [
        {"topic_id": TOPICS[0], "reaction": "meh"},
        {"topic_id": TOPICS[0], "reaction": "good", "note": "x" * 281},
        {"reaction": "good"},
    ],
)
def test_invalid_reactions_are_rejected(client: TestClient, body: dict[str, Any]) -> None:
    plan_id = create(client)

    response = client.post(f"/plans/{plan_id}/next-activity/feedback", json=body)

    assert response.status_code == 422


def test_reactions_need_the_owner_and_a_topic_of_the_plan(client: TestClient) -> None:
    plan_id = create(client)

    assert react(client, plan_id, topic_id="not-in-plan").status_code == 404
    other = client.post(
        f"/plans/{plan_id}/next-activity/feedback",
        json={"topic_id": TOPICS[0], "reaction": "good"},
        headers=OTHER,
    )
    assert other.status_code == 404


def test_forget_me_erases_the_learners_memory(
    client: TestClient, memory: InProcessLearnerMemory
) -> None:
    plan_id = create(client)
    react(client, plan_id)
    suggest(client, plan_id)

    response = client.delete("/learner/memory")

    assert response.status_code == 204
    assert suggest(client, plan_id)["memory_records_used"] == 0
    del client.headers["X-Learner-Id"]
    assert client.delete("/learner/memory").status_code == 400


class BrokenMemory:
    def recall(self, learner_id: str, query: str, limit: int) -> list[str]:
        raise ConnectionError("down")

    def remember(self, learner_id: str, plan_id: str, event: MemoryEvent) -> None:
        raise ConnectionError("down")

    def forget(self, learner_id: str) -> Forgotten:
        raise ConnectionError("down")


@pytest.fixture
def broken_client(repository: FakePlanRepository, tracer_provider: Any) -> Any:
    app = create_app(
        repository,
        tracer_provider=tracer_provider,
        course_material=material_service(),
        learner_memory=BrokenMemory(),
    )
    with TestClient(app, headers=LEARNER_HEADERS) as test_client:
        yield test_client


def test_memory_failure_never_breaks_a_suggestion(
    broken_client: TestClient, spans: InMemorySpanExporter
) -> None:
    plan_id = create(broken_client)

    body = suggest(broken_client, plan_id)

    assert body["source"] == "agent"
    assert body["memory_records_used"] == 0
    assert body["memory_status"] == "unavailable"
    statuses = {
        span.name: span.attributes["memory.status"]  # type: ignore[index]
        for span in spans.get_finished_spans()
        if span.name in {"memory.recall", "memory.remember"}
    }
    assert statuses == {"memory.recall": "unavailable", "memory.remember": "unavailable"}


def test_a_reaction_that_cannot_be_stored_says_so(broken_client: TestClient) -> None:
    plan_id = create(broken_client)

    response = react(broken_client, plan_id)

    assert response.status_code == 200
    assert response.json() == {"remembered": False}


def test_forgetting_that_fails_is_reported(broken_client: TestClient) -> None:
    response = broken_client.delete("/learner/memory")

    assert response.status_code == 503
    assert response.json() == {"detail": "Your memory could not be erased. Please try again."}


def test_the_browser_may_delete(client: TestClient) -> None:
    response = client.options(
        "/learner/memory",
        headers={
            "Origin": "http://localhost:3000",
            "Access-Control-Request-Method": "DELETE",
            "Access-Control-Request-Headers": "X-Learner-Id",
        },
    )

    assert response.status_code == 200
    assert "DELETE" in response.headers["access-control-allow-methods"]


def test_suggestions_are_traced_and_logs_stay_content_free(
    client: TestClient, spans: InMemorySpanExporter, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="study_planner_api")
    plan_id = create(client)
    react(client, plan_id, note="Secret note text")
    spans.clear()

    body = suggest(client, plan_id)
    react(client, plan_id, reaction="good")
    client.delete("/learner/memory")

    names = {span.name for span in spans.get_finished_spans()}
    assert {
        "memory.recall",
        "chooser.call",
        "progress.read",
        "next_activity.rule_check",
        "memory.remember",
        "memory.forget",
    } <= names
    server = [
        span
        for span in spans.get_finished_spans()
        if span.kind.name == "SERVER" and span.attributes and span.attributes.get("http.route")
    ]
    assert len(server) == 3
    assert all(span.attributes and span.attributes["learner.id"] == LEARNER_ID for span in server)
    assert LEARNER_ID not in caplog.text
    assert "Secret note text" not in caplog.text
    assert body["reason"] not in caplog.text
    assert (
        f"next_activity_suggested plan_id={plan_id} topic_id={TOPICS[0]} source=agent "
        "fallback_reason=None memory_status=ok memory_records_used=1" in caplog.text
    )
    assert f"next_activity_feedback plan_id={plan_id} topic_id={TOPICS[0]} reaction=good" in (
        caplog.text
    )
    assert "learner_memory_forgotten records=2 events=3" in caplog.text


def test_without_an_injected_memory_the_configured_one_is_built_once(
    repository: FakePlanRepository, tracer_provider: Any
) -> None:
    app = create_app(
        repository, tracer_provider=tracer_provider, course_material=material_service()
    )
    with TestClient(app, headers=LEARNER_HEADERS) as test_client:
        plan_id = create(test_client)
        react(test_client, plan_id)

        assert suggest(test_client, plan_id)["memory_records_used"] == 1
    assert isinstance(app.state.learner_memory, InProcessLearnerMemory)
