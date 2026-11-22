"""Slice 4c API contract: revisions, version history, conflicts (AC-01 to AC-06, AC-09)."""

import logging
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.domain import StudyPlan
from study_planner_api.learner_memory import Forgotten, InProcessLearnerMemory, MemoryEvent
from study_planner_api.main import create_app
from study_planner_api.repository import VersionConflictError
from tests.doubles import LEARNER_HEADERS, LEARNER_ID, FakePlanRepository, material_service

REQUEST = {
    "subject_id": "aws-bedrock-agentcore",
    "goal": "Ship an agent on Runtime",
    "weekly_minutes": 300,
    "target_weeks": 8,
}
OTHER = {"X-Learner-Id": str(uuid4())}
TOPICS = [
    "agent-fundamentals",
    "strands-fundamentals",
    "bedrock-models",
    "tools-and-mcp",
    "agentcore-runtime",
]


def create(client: TestClient, goal: str = "Ship an agent on Runtime") -> dict[str, Any]:
    response = client.post("/plans", json={**REQUEST, "goal": goal})
    assert response.status_code == 201
    return dict(response.json())


def revise(client: TestClient, plan_id: str, **body: Any) -> Any:
    return client.post(f"/plans/{plan_id}/revisions", json={"expected_version": 1, **body})


def test_a_revision_returns_the_next_version_with_what_changed(client: TestClient) -> None:
    plan = create(client)

    response = revise(client, plan["plan_id"], weekly_minutes=120, reason="Less time now")

    assert response.status_code == 201
    body = response.json()
    assert (body["plan_id"], body["version"], body["latest_version"]) == (plan["plan_id"], 2, 2)
    assert (body["weekly_minutes"], body["target_weeks"], body["goal"]) == (
        120,
        8,
        "Ship an agent on Runtime",
    )
    assert body["reason"] == "Less time now"
    assert body["correlation_id"] != plan["correlation_id"]
    assert response.headers["X-Correlation-ID"] == body["correlation_id"]
    assert body["what_changed"]["constraints"] == [
        {"field": "weekly_minutes", "before": "300", "after": "120"}
    ]
    assert body["what_changed"]["topics"][0] == {
        "topic_id": "agent-fundamentals",
        "before": 480,
        "after": 192,
    }
    assert body["what_changed"]["frozen_topics"] == []
    assert sum(a["suggested_minutes"] for a in body["activities"]) == 960
    assert body["generation"]["prompt_version"] == "plan_explainer_v5"
    latest = client.get(f"/plans/{plan['plan_id']}").json()
    assert (latest["version"], latest["latest_version"]) == (2, 2)
    assert latest["what_changed"] == body["what_changed"]


def test_a_first_version_has_no_changes(client: TestClient) -> None:
    plan = create(client)

    assert (plan["version"], plan["latest_version"]) == (1, 1)
    assert (plan["reason"], plan["what_changed"]) == (None, None)


def test_done_topics_are_kept_and_progress_follows_the_latest_version(client: TestClient) -> None:
    plan = create(client)
    pid = plan["plan_id"]
    client.put(f"/plans/{pid}/progress/{TOPICS[0]}", json={"status": "done"})

    body = revise(client, pid, target_weeks=4).json()

    assert body["activities"][0] == {**plan["activities"][0], "progress_status": "done"}
    assert body["what_changed"]["frozen_topics"] == [TOPICS[0]]
    client.put(f"/plans/{pid}/progress/{TOPICS[1]}", json={"status": "done"})
    latest = client.get(f"/plans/{pid}").json()
    assert [a["progress_status"] for a in latest["activities"][:2]] == ["done", "done"]
    suggestion = client.post(f"/plans/{pid}/next-activity").json()
    assert suggestion["topic_id"] == TOPICS[2]
    assert suggestion["minutes"] <= 300


def test_history_and_older_versions_are_readable_and_unchanged(client: TestClient) -> None:
    plan = create(client)
    pid = plan["plan_id"]
    revise(client, pid, goal="Deploy to Runtime", reason="New focus")

    history = client.get(f"/plans/{pid}/versions")
    assert history.status_code == 200
    assert [(v["version"], v["reason"], v["goal"]) for v in history.json()] == [
        (1, None, "Ship an agent on Runtime"),
        (2, "New focus", "Deploy to Runtime"),
    ]
    assert set(history.json()[0]) == {
        "version",
        "created_at",
        "reason",
        "weekly_minutes",
        "target_weeks",
        "goal",
    }
    first = client.get(f"/plans/{pid}/versions/1").json()
    assert {**first, "latest_version": 1} == plan
    assert first["latest_version"] == 2
    assert client.get(f"/plans/{pid}/versions/3").status_code == 404
    assert client.get(f"/plans/{uuid4()}/versions").status_code == 404
    assert client.get(f"/plans/{uuid4()}/versions/1").status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"weekly_minutes": 300, "goal": "Ship an agent on Runtime"},
        {"reason": "   "},
        {},
        {"weekly_minutes": 0},
        {"target_weeks": -1},
        {"goal": ""},
        {"reason": "x" * 281},
        {"expected_version": 0, "reason": "x"},
    ],
)
def test_a_revision_must_change_something_valid(client: TestClient, body: dict[str, Any]) -> None:
    plan = create(client)

    response = revise(client, plan["plan_id"], **body)

    assert response.status_code == 422


def test_nothing_changing_is_explained(client: TestClient) -> None:
    plan = create(client)

    response = revise(client, plan["plan_id"], weekly_minutes=300)

    assert response.json() == {"detail": "Change at least one value or give a reason"}


def test_only_the_owner_may_revise(client: TestClient) -> None:
    plan = create(client)
    pid = plan["plan_id"]

    assert (
        client.post(
            f"/plans/{pid}/revisions", json={"expected_version": 1, "reason": "x"}, headers=OTHER
        ).status_code
        == 404
    )
    assert revise(client, str(uuid4()), reason="x").status_code == 404
    del client.headers["X-Learner-Id"]
    assert revise(client, pid, reason="x").status_code == 400


def test_a_stale_version_is_a_conflict(client: TestClient) -> None:
    plan = create(client)
    revise(client, plan["plan_id"], reason="first")

    response = revise(client, plan["plan_id"], reason="second, from an old screen")

    assert response.status_code == 409
    assert response.json() == {
        "detail": {
            "message": "This plan changed. Reload to see the latest version.",
            "current_version": 2,
        }
    }


def test_a_finished_plan_cannot_be_revised(client: TestClient) -> None:
    plan = create(client)
    for topic in TOPICS:
        client.put(f"/plans/{plan['plan_id']}/progress/{topic}", json={"status": "done"})

    response = revise(client, plan["plan_id"], reason="more")

    assert response.status_code == 409
    assert response.json()["detail"]["message"] == "Nothing left to re-plan: every topic is done."


def test_a_plan_holds_at_most_twenty_versions(client: TestClient) -> None:
    plan = create(client)
    for version in range(1, 20):
        assert (
            revise(
                client, plan["plan_id"], expected_version=version, reason=f"r{version}"
            ).status_code
            == 201
        )

    response = revise(client, plan["plan_id"], expected_version=20, reason="one more")

    assert response.status_code == 409
    assert response.json()["detail"] == {
        "message": "This plan has reached 20 versions.",
        "current_version": 20,
    }


class RacingRepository(FakePlanRepository):
    """Another revision wins between our read and our write."""

    def create_version(self, plan: StudyPlan, expected_version: int) -> None:
        raise VersionConflictError(plan.plan_id)


def test_a_revision_that_loses_a_race_is_a_conflict(tracer_provider: Any) -> None:
    app = create_app(
        RacingRepository(), tracer_provider=tracer_provider, course_material=material_service()
    )
    with TestClient(app, headers=LEARNER_HEADERS) as client:
        plan = create(client)

        response = revise(client, plan["plan_id"], reason="x")

    assert response.status_code == 409
    assert response.json()["detail"]["current_version"] == 1


def test_a_failed_agent_still_creates_a_labelled_baseline_version(client: TestClient) -> None:
    plan = create(client)

    body = revise(client, plan["plan_id"], goal="Ship it #fail-agent").json()

    assert body["version"] == 2
    assert (body["generation"]["source"], body["generation"]["fallback_reason"]) == (
        "baseline",
        "model_error",
    )


def test_the_revision_is_remembered(client: TestClient, memory: InProcessLearnerMemory) -> None:
    plan = create(client)
    pid = plan["plan_id"]

    revise(client, pid, weekly_minutes=120, target_weeks=6, reason="Less time now")
    revise(client, pid, expected_version=2, goal="Deploy to Runtime")

    assert memory._events[LEARNER_ID][pid] == [
        MemoryEvent(
            "USER",
            "I revised my plan. Reason: Less time now. "
            "Changes: minutes per week 300 → 120; target weeks 8 → 6.",
        ),
        MemoryEvent(
            "USER", "I revised my plan. Changes: goal Ship an agent on Runtime → Deploy to Runtime."
        ),
    ]


class BrokenMemory:
    def recall(self, learner_id: str, query: str, limit: int) -> list[str]:
        raise ConnectionError("down")

    def remember(self, learner_id: str, plan_id: str, event: MemoryEvent) -> None:
        raise ConnectionError("down")

    def forget(self, learner_id: str) -> Forgotten:
        raise ConnectionError("down")


def test_memory_failure_does_not_fail_a_revision(
    repository: FakePlanRepository, tracer_provider: Any
) -> None:
    app = create_app(
        repository,
        tracer_provider=tracer_provider,
        course_material=material_service(),
        learner_memory=BrokenMemory(),
    )
    with TestClient(app, headers=LEARNER_HEADERS) as client:
        plan = create(client)

        assert revise(client, plan["plan_id"], reason="x").status_code == 201


def test_revisions_are_traced_and_logs_stay_content_free(
    client: TestClient, spans: InMemorySpanExporter, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="study_planner_api")
    plan = create(client)
    pid = plan["plan_id"]
    spans.clear()

    revise(client, pid, reason="Secret reason text")
    revise(client, pid, reason="stale")

    revisions = [s for s in spans.get_finished_spans() if s.name == "plan.revise"]
    assert [
        (s.attributes["revision.from_version"], s.attributes["revision.result"])  # type: ignore[index]
        for s in revisions
    ] == [(1, "created"), (1, "conflict")]
    assert revisions[0].attributes["revision.to_version"] == 2  # type: ignore[index]
    names = {s.name for s in spans.get_finished_spans()}
    assert {"plan.freeze", "plan.explain", "plan.diff", "memory.remember"} <= names
    assert "Secret reason text" not in caplog.text
    assert LEARNER_ID not in caplog.text
    assert (
        f"plan_revised plan_id={pid} from_version=1 to_version=2 source=agent fallback_reason=None"
        in caplog.text
    )


def test_a_reason_ending_with_a_full_stop_is_remembered_once(
    client: TestClient, memory: InProcessLearnerMemory
) -> None:
    plan = create(client)

    revise(client, plan["plan_id"], weekly_minutes=120, reason="Less time now.")

    (event,) = memory._events[LEARNER_ID][plan["plan_id"]]
    assert event.text == (
        "I revised my plan. Reason: Less time now. Changes: minutes per week 300 → 120."
    )
