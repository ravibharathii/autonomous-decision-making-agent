"""Slice 5b API contract: draft, approve or reject, retry and history (AC-03 to AC-09)."""

import json
import logging
from collections.abc import Iterator
from dataclasses import replace
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.fake_drafter import FAILURE_MARKER, UNSAFE_MARKER
from study_planner_api.fake_github import FakeGitHub
from study_planner_api.local_course_material import LocalRetriever
from study_planner_api.main import create_app
from study_planner_api.tool_gateway import LocalToolGateway
from tests.doubles import (
    LEARNER_HEADERS,
    LEARNER_ID,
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
OTHER = {"X-Learner-Id": str(uuid4())}
CANARY = "github_pat_CANARY0000000000000000000000000000000000000000"


class LeakyGitHub(FakeGitHub):
    """A GitHub whose error text contains a token, to prove the app never passes it on."""

    def run(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        result = super().run(tool, arguments)
        if "error" in result:
            result["error"] += f" (sent Authorization: Bearer {CANARY})"
        return result


@pytest.fixture
def github() -> FakeGitHub:
    return LeakyGitHub("o/study-log-sandbox")


@pytest.fixture
def client(github: FakeGitHub, tmp_path: Any) -> Iterator[TestClient]:
    from tests.conftest import TEST_PROVIDER

    tools = LocalToolGateway(["aws-bedrock-agentcore"], LocalRetriever(tmp_path), github=github)
    app = create_app(
        FakePlanRepository(),
        tracer_provider=TEST_PROVIDER,
        course_material=material_service(),
        tools=tools,
        study_logs=FakeStudyLogRepository(),
    )
    with TestClient(app, headers=LEARNER_HEADERS) as test_client:
        yield test_client


def plan(client: TestClient) -> str:
    response = client.post("/plans", json=REQUEST)
    assert response.status_code == 201
    return str(response.json()["plan_id"])


def draft(client: TestClient, plan_id: str, note: str | None = None) -> Any:
    return client.post(f"/plans/{plan_id}/study-logs", json={"note": note} if note else {})


def decide(client: TestClient, plan_id: str, log: dict[str, Any], decision: str = "approve") -> Any:
    return client.post(
        f"/plans/{plan_id}/study-logs/{log['log_id']}/decision",
        json={"decision": decision, "content_sha256": log["content_sha256"]},
    )


def test_a_draft_shows_exactly_what_will_be_posted(
    client: TestClient, github: FakeGitHub, spans: InMemorySpanExporter
) -> None:
    plan_id = plan(client)

    response = draft(client, plan_id, "Felt good")

    assert response.status_code == 201
    log = response.json()
    assert log["status"] == "awaiting_approval"
    assert log["repository"] == "local/study-log-sandbox"
    assert log["source"] == "agent" and log["fallback_reason"] is None
    assert log["body"].endswith(f"study-log-id: {log['log_id']}")
    assert "Felt good" in log["body"]
    assert len(log["content_sha256"]) == 64 and log["expires_at"]
    assert [e["type"] for e in log["events"]] == ["drafted"]
    assert github.issues == []
    names = [s.name for s in spans.get_finished_spans()]
    assert "study_log.draft" in names and "drafter.call" in names


def test_approve_posts_once_and_returns_the_link(client: TestClient, github: FakeGitHub) -> None:
    plan_id = plan(client)
    log = draft(client, plan_id).json()

    first = decide(client, plan_id, log)
    again = decide(client, plan_id, log)

    assert first.status_code == 200 and again.status_code == 200
    assert first.json()["status"] == "sent" and first.json()["issue_number"] == 1
    assert again.json()["issue_number"] == 1
    assert len(github.issues) == 1
    assert github.issues[0]["body"] == log["body"]
    assert [e["type"] for e in first.json()["events"]] == ["drafted", "approved", "sending", "sent"]
    assert first.json()["events"][1]["actor"] == LEARNER_ID


def test_reject_and_history(client: TestClient, github: FakeGitHub) -> None:
    plan_id = plan(client)
    log = draft(client, plan_id).json()

    rejected = decide(client, plan_id, log, "reject")
    history = client.get(f"/plans/{plan_id}/study-logs")

    assert rejected.status_code == 200 and rejected.json()["status"] == "rejected"
    assert history.status_code == 200
    assert [entry["status"] for entry in history.json()] == ["rejected"]
    assert decide(client, plan_id, log).status_code == 409
    assert github.issues == []


def test_only_the_owner_reaches_a_plan_s_logs(client: TestClient) -> None:
    plan_id = plan(client)
    log = draft(client, plan_id).json()
    unknown = str(uuid4())

    assert client.post(f"/plans/{plan_id}/study-logs", json={}, headers=OTHER).status_code == 404
    assert client.get(f"/plans/{plan_id}/study-logs", headers=OTHER).status_code == 404
    assert client.post(f"/plans/{unknown}/study-logs", json={}).status_code == 404
    response = client.post(
        f"/plans/{plan_id}/study-logs/{log['log_id']}/decision",
        json={"decision": "approve", "content_sha256": log["content_sha256"]},
        headers=OTHER,
    )
    assert response.status_code == 404
    assert (
        client.post(
            f"/plans/{plan_id}/study-logs", json={}, headers={"X-Learner-Id": ""}
        ).status_code
        == 400
    )
    missing = {**log, "log_id": str(uuid4())}
    assert decide(client, plan_id, missing).status_code == 404
    assert client.post(f"/plans/{plan_id}/study-logs/{uuid4()}/retry").status_code == 404


def test_stale_or_invalid_requests(client: TestClient) -> None:
    plan_id = plan(client)
    log = draft(client, plan_id).json()

    pending = draft(client, plan_id)
    mismatch = decide(client, plan_id, {**log, "content_sha256": "0" * 64})
    invalid = client.post(
        f"/plans/{plan_id}/study-logs/{log['log_id']}/decision",
        json={"decision": "send", "content_sha256": "x"},
    )

    assert pending.status_code == 409 and pending.json()["detail"]["log"]["log_id"] == log["log_id"]
    assert mismatch.status_code == 409
    assert invalid.status_code == 422


@pytest.mark.parametrize(
    "note", ["Thanks @octocat", "see https://example.com", "<b>hi</b>", "x" * 281]
)
def test_an_unsafe_note_is_refused_before_any_model_call(
    client: TestClient, note: str, spans: InMemorySpanExporter
) -> None:
    plan_id = plan(client)
    spans.clear()

    response = draft(client, plan_id, note)

    assert response.status_code == 422
    assert "drafter.call" not in [s.name for s in spans.get_finished_spans()]


def test_a_failed_or_unsafe_agent_draft_becomes_the_template(client: TestClient) -> None:
    plan_id = plan(client)

    failed = draft(client, plan_id, f"Week went well {FAILURE_MARKER}").json()
    decide(client, plan_id, failed, "reject")
    unsafe = draft(client, plan_id, f"Week went well {UNSAFE_MARKER}").json()

    assert (failed["source"], failed["fallback_reason"]) == ("template", "model_error")
    assert (unsafe["source"], unsafe["fallback_reason"]) == ("template", "unsafe_draft")
    assert "@octocat" not in unsafe["body"]


@pytest.mark.parametrize(
    ("failure", "reason", "retryable"),
    [("401", "credential_invalid", False), ("429", "rate_limited", True)],
)
def test_github_failures_are_502_with_a_reason_and_never_the_error_text(
    client: TestClient,
    github: FakeGitHub,
    spans: InMemorySpanExporter,
    caplog: pytest.LogCaptureFixture,
    failure: str,
    reason: str,
    retryable: bool,
) -> None:
    caplog.set_level(logging.INFO, logger="study_planner_api")
    plan_id = plan(client)
    log = draft(client, plan_id).json()
    github.fail = failure

    response = decide(client, plan_id, log)

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail["log"]["status"] == "failed"
    assert (detail["log"]["failure_reason"], detail["log"]["retryable"]) == (reason, retryable)
    exported = json.dumps([dict(s.attributes or {}) for s in spans.get_finished_spans()])
    for place in (response.text, caplog.text, exported):
        assert CANARY not in place and "Bad credentials" not in place
    result = next(s for s in spans.get_finished_spans() if s.name == "study_log.result")
    assert result.attributes is not None
    assert result.attributes["study_log.github_status"] == int(failure)


def test_an_unknown_outcome_waits_then_retries_without_a_duplicate(
    client: TestClient, github: FakeGitHub
) -> None:
    plan_id = plan(client)
    log = draft(client, plan_id).json()
    github.fail = "timeout_after"

    unknown = decide(client, plan_id, log)
    too_soon = client.post(f"/plans/{plan_id}/study-logs/{log['log_id']}/retry")

    assert unknown.status_code == 502 and unknown.json()["detail"]["log"]["status"] == "unknown"
    assert too_soon.status_code == 409
    assert too_soon.json()["detail"]["retry_after"] == 60
    assert too_soon.headers["Retry-After"] == "60"
    assert len(github.issues) == 1


def test_a_retryable_failure_is_sent_by_retry(client: TestClient, github: FakeGitHub) -> None:
    plan_id = plan(client)
    log = draft(client, plan_id).json()
    github.fail = "429"
    decide(client, plan_id, log)

    retried = client.post(f"/plans/{plan_id}/study-logs/{log['log_id']}/retry")

    assert retried.status_code == 200 and retried.json()["status"] == "sent"
    assert len(github.issues) == 1
    rejected = draft(client, plan_id).json()
    decide(client, plan_id, rejected, "reject")
    assert client.post(f"/plans/{plan_id}/study-logs/{rejected['log_id']}/retry").status_code == 409


def test_the_daily_limit_and_a_missing_github_tool(client: TestClient) -> None:
    plan_id = plan(client)
    for _ in range(3):
        decide(client, plan_id, draft(client, plan_id).json())

    assert draft(client, plan_id).status_code == 429


def test_sends_are_refused_when_github_is_not_offered(github: FakeGitHub, tmp_path: Any) -> None:
    from tests.conftest import TEST_PROVIDER

    class NoGitHub(LocalToolGateway):
        def offers(self, tool: str) -> bool:
            return False

    tools = NoGitHub(["aws-bedrock-agentcore"], LocalRetriever(tmp_path), github=github)
    app = create_app(
        FakePlanRepository(),
        tracer_provider=TEST_PROVIDER,
        course_material=material_service(),
        tools=tools,
        study_logs=FakeStudyLogRepository(),
    )
    with TestClient(app, headers=LEARNER_HEADERS) as client:
        plan_id = plan(client)
        log = draft(client, plan_id).json()
        github.fail = "429"

        refused = decide(client, plan_id, log)

        assert refused.status_code == 503
        assert client.get(f"/plans/{plan_id}/study-logs").json()[0]["status"] == (
            "awaiting_approval"
        )
        assert client.post(f"/plans/{plan_id}/study-logs/{log['log_id']}/retry").status_code == 409


def test_an_expired_draft_is_gone(client: TestClient) -> None:
    plan_id = plan(client)
    log = draft(client, plan_id).json()
    logs = client.app.state.study_logs  # type: ignore[attr-defined]
    logs.logs[log["log_id"]] = replace(
        logs.logs[log["log_id"]], expires_at="2026-01-01T00:00:00.000Z"
    )

    response = decide(client, plan_id, log)

    assert response.status_code == 410
    assert response.json()["detail"]["log"]["status"] == "expired"


def test_the_repository_shown_comes_from_configuration() -> None:
    from study_planner_api.study_log_api import StudyLogConfigurationError, repository_name

    assert repository_name({}) == "local/study-log-sandbox"
    gateway = {"TOOLS_BACKEND": "gateway"}
    assert repository_name({**gateway, "STUDY_LOG_REPOSITORY": "o/r"}) == "o/r"
    for bad in ("", "o", "o/", "/r", "o/r/x"):
        with pytest.raises(StudyLogConfigurationError):
            repository_name({**gateway, "STUDY_LOG_REPOSITORY": bad})


def test_logs_are_stored_in_the_plans_table_by_default(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    from tests.conftest import TEST_PROVIDER

    queried: list[dict[str, Any]] = []

    class Table:
        name = "study-planner"

        def query(self, **query: Any) -> dict[str, Any]:
            queried.append(query)
            return {"Items": []}

    monkeypatch.setattr("study_planner_api.main.table_factory", lambda env: lambda: Table())
    app = create_app(
        FakePlanRepository(),
        tracer_provider=TEST_PROVIDER,
        course_material=material_service(),
        tools=LocalToolGateway(["aws-bedrock-agentcore"], LocalRetriever(tmp_path)),
    )
    with TestClient(app, headers=LEARNER_HEADERS) as client:
        plan_id = plan(client)

        assert client.get(f"/plans/{plan_id}/study-logs").json() == []
    assert len(queried) == 1
