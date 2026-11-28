"""Slice 4a API contract: anonymous learner ID, My plans, progress per topic."""

import logging
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.repository import PlanNotFoundError
from tests.doubles import LEARNER_ID, FakePlanRepository

REQUEST = {
    "subject_id": "aws-bedrock-agentcore",
    "goal": "Deploy a working AgentCore agent",
    "weekly_minutes": 300,
    "target_weeks": 8,
}
OTHER = {"X-Learner-Id": str(uuid4())}
FIRST_TOPIC = "agent-fundamentals"


def create(client: TestClient, **headers: str) -> dict[str, Any]:
    response = client.post("/plans", json=REQUEST, headers=headers or None)
    assert response.status_code == 201
    return dict(response.json())


@pytest.mark.parametrize("path", ["/plans"])
@pytest.mark.parametrize("method", ["get", "post"])
@pytest.mark.parametrize("value", [None, "", "not-a-uuid", "1234"])
def test_create_and_list_need_a_valid_learner_id(
    client: TestClient, method: str, path: str, value: str | None
) -> None:
    del client.headers["X-Learner-Id"]
    headers = {} if value is None else {"X-Learner-Id": value}

    response = getattr(client, method)(
        path, headers=headers, **({"json": REQUEST} if method == "post" else {})
    )

    assert response.status_code == 400
    assert response.json() == {"detail": "X-Learner-Id must be a UUID"}


def test_a_created_plan_is_owned_and_timestamped_but_never_exposes_the_learner(
    client: TestClient, repository: FakePlanRepository
) -> None:
    created = create(client)

    stored = repository.plans[created["plan_id"]]
    assert stored.learner_id == LEARNER_ID
    assert stored.created_at is not None and stored.created_at.endswith("Z")
    assert created["created_at"] == stored.created_at
    assert "learner_id" not in created
    assert all(a["progress_status"] == "not_started" for a in created["activities"])


def test_the_learner_id_is_normalised(client: TestClient, repository: FakePlanRepository) -> None:
    created = create(client, **{"X-Learner-Id": LEARNER_ID.upper()})

    assert repository.plans[created["plan_id"]].learner_id == LEARNER_ID


def test_my_plans_lists_only_the_callers_plans_newest_first(client: TestClient) -> None:
    first = create(client)
    second = create(client)
    create(client, **OTHER)

    response = client.get("/plans")

    assert response.status_code == 200
    body = response.json()
    assert [p["plan_id"] for p in body["plans"]] == [second["plan_id"], first["plan_id"]]
    assert body["next_cursor"] is None
    assert body["plans"][0] == {
        "plan_id": second["plan_id"],
        "subject_id": REQUEST["subject_id"],
        "goal": REQUEST["goal"],
        "status": "active",
        "created_at": second["created_at"],
    }


def test_my_plans_is_paged_twenty_at_a_time(client: TestClient) -> None:
    for _ in range(21):
        create(client)

    first = client.get("/plans").json()
    second = client.get("/plans", params={"cursor": first["next_cursor"]}).json()

    assert len(first["plans"]) == 20
    assert len(second["plans"]) == 1
    assert second["next_cursor"] is None


def test_an_invalid_cursor_is_a_bad_request(client: TestClient) -> None:
    response = client.get("/plans", params={"cursor": "garbage"})

    assert response.status_code == 400
    assert response.json() == {"detail": "cursor is not valid"}


def test_opening_a_plan_by_link_needs_no_learner_id_and_shows_progress(
    client: TestClient,
) -> None:
    created = create(client)
    client.put(f"/plans/{created['plan_id']}/progress/{FIRST_TOPIC}", json={"status": "done"})
    del client.headers["X-Learner-Id"]

    response = client.get(f"/plans/{created['plan_id']}")

    assert response.status_code == 200
    body = response.json()
    assert "learner_id" not in body
    statuses = {a["topic_id"]: a["progress_status"] for a in body["activities"]}
    assert statuses[FIRST_TOPIC] == "done"
    assert set(statuses.values()) == {"done", "not_started"}


@pytest.mark.parametrize("status", ["not_started", "in_progress", "done"])
def test_progress_is_recorded_per_topic(client: TestClient, status: str) -> None:
    created = create(client)

    response = client.put(
        f"/plans/{created['plan_id']}/progress/{FIRST_TOPIC}", json={"status": status}
    )

    assert response.status_code == 200
    body = response.json()
    assert (body["topic_id"], body["status"]) == (FIRST_TOPIC, status)
    assert body["updated_at"].endswith("Z")


def test_repeating_a_progress_update_is_harmless(client: TestClient) -> None:
    created = create(client)
    url = f"/plans/{created['plan_id']}/progress/{FIRST_TOPIC}"

    assert client.put(url, json={"status": "done"}).status_code == 200
    assert client.put(url, json={"status": "done"}).status_code == 200

    activities = client.get(f"/plans/{created['plan_id']}").json()["activities"]
    assert [a["progress_status"] for a in activities].count("done") == 1


def test_progress_on_someone_elses_plan_an_unknown_plan_or_topic_is_not_found(
    client: TestClient,
) -> None:
    created = create(client)
    plan_url = f"/plans/{created['plan_id']}/progress"

    responses = [
        client.put(f"{plan_url}/{FIRST_TOPIC}", json={"status": "done"}, headers=OTHER),
        client.put(f"/plans/{uuid4()}/progress/{FIRST_TOPIC}", json={"status": "done"}),
        client.put(f"{plan_url}/not-a-topic", json={"status": "done"}),
    ]

    assert [r.status_code for r in responses] == [404, 404, 404]
    assert all(r.json() == {"detail": "Plan was not found"} for r in responses[:2])
    assert responses[2].json() == {"detail": "Topic was not found in this plan"}


def test_progress_rejects_an_invalid_status_or_learner_id(client: TestClient) -> None:
    created = create(client)
    url = f"/plans/{created['plan_id']}/progress/{FIRST_TOPIC}"

    assert client.put(url, json={"status": "finished"}).status_code == 422
    assert (
        client.put(url, json={"status": "done"}, headers={"X-Learner-Id": "x"}).status_code == 400
    )


def test_progress_lost_to_a_race_is_not_found(
    client: TestClient, repository: FakePlanRepository, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The repository's own ownership condition is the final word."""
    created = create(client)

    def lost(plan_id: str, learner_id: str, progress: Any) -> None:
        raise PlanNotFoundError(plan_id)

    monkeypatch.setattr(repository, "record_progress", lost)

    response = client.put(
        f"/plans/{created['plan_id']}/progress/{FIRST_TOPIC}", json={"status": "done"}
    )

    assert response.status_code == 404


def test_the_browser_may_send_the_learner_header_and_put(client: TestClient) -> None:
    response = client.options(
        f"/plans/{uuid4()}/progress/{FIRST_TOPIC}",
        headers={
            "Origin": "http://127.0.0.1:3000",
            "Access-Control-Request-Method": "PUT",
            "Access-Control-Request-Headers": "content-type,x-learner-id",
        },
    )

    assert response.status_code == 200
    assert "PUT" in response.headers["access-control-allow-methods"]
    assert "x-learner-id" in response.headers["access-control-allow-headers"].lower()


def test_the_learner_id_is_traced_but_never_logged(
    client: TestClient, spans: InMemorySpanExporter, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="study_planner_api")
    created = create(client)
    client.get("/plans")
    client.put(f"/plans/{created['plan_id']}/progress/{FIRST_TOPIC}", json={"status": "done"})

    server_spans = [
        span
        for span in spans.get_finished_spans()
        if span.attributes
        and span.attributes.get("http.route") is not None
        and span.kind.name == "SERVER"
    ]
    assert len(server_spans) == 3
    assert all(
        span.attributes and span.attributes["learner.id"] == LEARNER_ID for span in server_spans
    )
    assert LEARNER_ID not in caplog.text
    assert (
        f"progress_recorded plan_id={created['plan_id']} topic_id={FIRST_TOPIC} status=done"
        in caplog.text
    )
