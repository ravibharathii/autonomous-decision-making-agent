"""Slice 5b: the study log's state machine, approval and idempotency (AC-03 to AC-06)."""

import logging
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.curricula import AWS_BEDROCK_AGENTCORE
from study_planner_api.domain import PlanRequest, StudyPlan
from study_planner_api.fake_github import FakeGitHub
from study_planner_api.planner import create_plan
from study_planner_api.study_log import DrafterResult, DraftRequest, StudyLogText
from study_planner_api.study_log_service import (
    DailyLimitError,
    DraftExpiredError,
    HashMismatchError,
    LogNotFoundError,
    NotRetryableError,
    PendingDraftError,
    RetryTooSoonError,
    SendUnavailableError,
    StudyLogService,
)
from study_planner_api.tool_gateway import ToolNotOfferedError, ToolUnavailableError
from tests.doubles import FakeStudyLogRepository

LEARNER = "9b2f1c3e-0000-4000-8000-000000000001"
START = datetime(2026, 11, 22, 9, 0, tzinfo=UTC)
TEXT = StudyLogText(title="Week 1: Agent Fundamentals done", body="Done. Strands is next.")


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


class Drafter:
    provider = "test"
    model_id = "test-drafter"

    def __init__(self) -> None:
        self.calls = 0

    def draft(self, request: DraftRequest, cancel: threading.Event) -> DrafterResult:
        self.calls += 1
        return DrafterResult(TEXT, 900, 200)


class Tools:
    """The app-only door of the tools port, over the fake GitHub, counting creates."""

    def __init__(self, github: FakeGitHub | None = None, offered: bool = True) -> None:
        self.github = github or FakeGitHub("o/r")
        self.offered = offered
        self.unreachable = False
        self.find_error: dict[str, Any] | None = None
        self.calls: list[str] = []

    def offers(self, tool: str) -> bool:
        if self.unreachable:
            raise ToolUnavailableError("gateway unreachable")
        return self.offered

    def call_app_only(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(tool)
        if not self.offered:
            raise ToolNotOfferedError(tool)
        if tool == "find_study_log_issues" and self.find_error is not None:
            return self.find_error
        try:
            return self.github.run(tool, arguments)
        except TimeoutError as error:
            raise ToolUnavailableError("timeout") from error


@pytest.fixture
def plan() -> StudyPlan:
    created = create_plan(
        PlanRequest("aws-bedrock-agentcore", "Ship an agent", 120, 4),
        AWS_BEDROCK_AGENTCORE,
        "plan-1",
        "corr",
    )
    return replace(created, learner_id=LEARNER)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def tools() -> Tools:
    return Tools()


@pytest.fixture
def logs() -> FakeStudyLogRepository:
    return FakeStudyLogRepository()


@pytest.fixture
def service(logs: FakeStudyLogRepository, tools: Tools, clock: Clock) -> StudyLogService:
    ids = iter(f"log-{n}" for n in range(1, 100))
    return StudyLogService(
        logs, lambda: tools, Drafter(), 5, "o/r", clock=clock, new_id=lambda: next(ids)
    )


def draft(service: StudyLogService, plan: StudyPlan, note: str | None = None) -> Any:
    return service.draft(plan, AWS_BEDROCK_AGENTCORE, LEARNER, note)


def approve(service: StudyLogService, plan: StudyPlan, log: Any) -> Any:
    return service.decide(plan, log.log_id, LEARNER, "approve", log.content_sha256)


def test_a_draft_awaits_approval_with_the_exact_text_to_send(
    service: StudyLogService, plan: StudyPlan, tools: Tools
) -> None:
    log = draft(service, plan, "Felt good")

    assert log.status == "awaiting_approval"
    assert log.repository == "o/r"
    assert log.title == TEXT.title
    assert log.body.endswith("study-log-id: log-1") and log.body.startswith(TEXT.body)
    assert log.source == "agent" and log.fallback_reason is None
    assert log.expires_at == "2026-11-23T09:00:00.000Z"
    assert [e.type for e in log.events] == ["drafted"]
    assert log.events[0].actor == "agent"
    assert log.events[0].content_sha256 == log.content_sha256
    assert tools.calls == []  # drafting never touches GitHub


def test_only_one_draft_may_await_approval(service: StudyLogService, plan: StudyPlan) -> None:
    pending = draft(service, plan)

    with pytest.raises(PendingDraftError) as raised:
        draft(service, plan)
    assert raised.value.log.log_id == pending.log_id


def test_an_expired_draft_does_not_block_a_new_one(
    service: StudyLogService, plan: StudyPlan, clock: Clock
) -> None:
    draft(service, plan)
    clock.advance(hours=25)

    assert draft(service, plan).log_id == "log-2"
    assert [log.status for log in service.history(plan)] == ["awaiting_approval", "expired"]


def test_approval_posts_the_stored_text_once(
    service: StudyLogService, plan: StudyPlan, tools: Tools, spans: InMemorySpanExporter
) -> None:
    log = draft(service, plan)

    sent = approve(service, plan, log)

    assert sent.status == "sent" and sent.issue_number == 1
    assert sent.issue_url == "https://example.invalid/o/r/issues/1"
    assert tools.github.issues[0]["body"] == log.body
    assert tools.github.issues[0]["title"] == log.title
    assert [e.type for e in sent.events] == ["drafted", "approved", "sending", "sent"]
    assert sent.events[1].actor == LEARNER and sent.events[3].issue_number == 1
    result = next(s for s in spans.get_finished_spans() if s.name == "study_log.result")
    assert result.attributes is not None and result.attributes["study_log.status"] == "sent"


def test_repeating_an_approval_returns_the_same_issue(
    service: StudyLogService, plan: StudyPlan, tools: Tools
) -> None:
    log = draft(service, plan)
    approve(service, plan, log)

    again = approve(service, plan, log)

    assert again.status == "sent" and again.issue_number == 1
    assert tools.calls == ["create_study_log_issue"]


def test_a_lost_race_returns_the_winner_s_state(
    service: StudyLogService, plan: StudyPlan, logs: FakeStudyLogRepository, tools: Tools
) -> None:
    log = draft(service, plan)
    logs.stale_reads = 1  # the next read sees awaiting_approval, but another request just won
    logs.force_status(log.log_id, "sending")

    current = approve(service, plan, log)

    assert current.status == "sending"
    assert tools.calls == []


def test_reject_is_final(service: StudyLogService, plan: StudyPlan, tools: Tools) -> None:
    log = draft(service, plan)

    rejected = service.decide(plan, log.log_id, LEARNER, "reject", log.content_sha256)

    assert rejected.status == "rejected"
    assert [e.type for e in rejected.events] == ["drafted", "rejected"]
    with pytest.raises(NotRetryableError):
        approve(service, plan, log)
    with pytest.raises(NotRetryableError):
        service.retry(plan, log.log_id, LEARNER)
    assert tools.calls == []


def test_a_different_hash_or_an_unknown_log_is_refused(
    service: StudyLogService, plan: StudyPlan
) -> None:
    log = draft(service, plan)

    with pytest.raises(HashMismatchError):
        service.decide(plan, log.log_id, LEARNER, "approve", "0" * 64)
    with pytest.raises(LogNotFoundError):
        service.decide(plan, "nope", LEARNER, "approve", log.content_sha256)
    with pytest.raises(LogNotFoundError):
        service.retry(plan, "nope", LEARNER)


def test_an_expired_draft_cannot_be_approved(
    service: StudyLogService, plan: StudyPlan, clock: Clock, tools: Tools
) -> None:
    log = draft(service, plan)
    clock.advance(hours=24, seconds=1)

    with pytest.raises(DraftExpiredError) as raised:
        approve(service, plan, log)

    assert raised.value.log.status == "expired"
    assert [e.type for e in raised.value.log.events] == ["drafted", "expired"]
    assert tools.calls == []


def test_missing_github_tools_refuse_the_send_and_change_nothing(
    service: StudyLogService, plan: StudyPlan, tools: Tools
) -> None:
    log = draft(service, plan)
    tools.offered = False

    with pytest.raises(SendUnavailableError):
        approve(service, plan, log)
    tools.offered, tools.unreachable = True, True
    with pytest.raises(SendUnavailableError):
        approve(service, plan, log)
    assert service.history(plan)[0].status == "awaiting_approval"


@pytest.mark.parametrize(
    ("failure", "reason", "retryable"),
    [
        ("401", "credential_invalid", False),
        ("403", "not_permitted", False),
        ("422", "rejected_by_github", False),
        ("429", "rate_limited", True),
    ],
)
def test_github_failures_are_recorded_with_their_reason(
    service: StudyLogService,
    plan: StudyPlan,
    tools: Tools,
    failure: str,
    reason: str,
    retryable: bool,
) -> None:
    tools.github.fail = failure

    failed = approve(service, plan, draft(service, plan))

    assert failed.status == "failed"
    assert (failed.failure_reason, failed.retryable) == (reason, retryable)
    assert failed.events[-1].type == "failed"
    assert failed.events[-1].github_status == int(failure)
    if not retryable:
        with pytest.raises(NotRetryableError):
            service.retry(plan, failed.log_id, LEARNER)


def test_a_retryable_failure_is_sent_on_retry(
    service: StudyLogService, plan: StudyPlan, tools: Tools
) -> None:
    tools.github.fail = "429"
    failed = approve(service, plan, draft(service, plan))

    sent = service.retry(plan, failed.log_id, LEARNER)

    assert sent.status == "sent" and len(tools.github.issues) == 1
    assert tools.calls == ["create_study_log_issue", "create_study_log_issue"]


def test_a_timeout_after_the_write_is_reconciled_not_duplicated(
    service: StudyLogService, plan: StudyPlan, tools: Tools, clock: Clock
) -> None:
    tools.github.fail = "timeout_after"
    unknown = approve(service, plan, draft(service, plan))
    assert unknown.status == "unknown" and len(tools.github.issues) == 1

    with pytest.raises(RetryTooSoonError) as too_soon:
        service.retry(plan, unknown.log_id, LEARNER)
    assert too_soon.value.retry_after == 60
    clock.advance(seconds=60)
    sent = service.retry(plan, unknown.log_id, LEARNER)

    assert sent.status == "sent" and sent.issue_number == 1
    assert len(tools.github.issues) == 1
    assert sent.events[-1].type == "reconciled"
    assert tools.calls == ["create_study_log_issue", "find_study_log_issues"]


def test_a_timeout_before_the_write_creates_on_retry(
    service: StudyLogService, plan: StudyPlan, tools: Tools, clock: Clock
) -> None:
    tools.github.fail = "timeout_before"
    unknown = approve(service, plan, draft(service, plan))
    clock.advance(seconds=61)

    sent = service.retry(plan, unknown.log_id, LEARNER)

    assert sent.status == "sent" and len(tools.github.issues) == 1
    assert tools.calls[-2:] == ["find_study_log_issues", "create_study_log_issue"]


def test_if_github_cannot_be_checked_nothing_is_created(
    service: StudyLogService, plan: StudyPlan, tools: Tools, clock: Clock
) -> None:
    tools.github.fail = "timeout_before"
    unknown = approve(service, plan, draft(service, plan))
    clock.advance(seconds=61)
    tools.find_error = {"error": "internal"}

    still = service.retry(plan, unknown.log_id, LEARNER)

    assert still.status == "unknown" and still.failure_reason == "reconcile_failed"
    assert tools.github.issues == []
    assert "create_study_log_issue" not in tools.calls[1:]


def test_a_send_stuck_in_sending_can_be_retried_after_the_wait(
    service: StudyLogService, plan: StudyPlan, logs: FakeStudyLogRepository, clock: Clock
) -> None:
    log = draft(service, plan)
    logs.force_status(log.log_id, "sending", sending_at="2026-11-22T09:00:00.000Z")

    with pytest.raises(RetryTooSoonError):
        service.retry(plan, log.log_id, LEARNER)
    clock.advance(seconds=90)
    assert service.retry(plan, log.log_id, LEARNER).status == "sent"


def test_a_retry_with_the_github_tools_missing_changes_nothing(
    service: StudyLogService, plan: StudyPlan, tools: Tools
) -> None:
    tools.github.fail = "429"
    failed = approve(service, plan, draft(service, plan))
    tools.offered = False

    with pytest.raises(SendUnavailableError):
        service.retry(plan, failed.log_id, LEARNER)
    assert service.history(plan)[0].status == "failed"


def test_at_most_three_logs_are_sent_per_plan_per_day(
    service: StudyLogService, plan: StudyPlan, clock: Clock
) -> None:
    for _ in range(3):
        approve(service, plan, draft(service, plan))

    with pytest.raises(DailyLimitError):
        draft(service, plan)
    clock.advance(days=1)
    assert draft(service, plan).status == "awaiting_approval"


def test_history_is_newest_first_and_logs_hold_no_content(
    service: StudyLogService,
    plan: StudyPlan,
    clock: Clock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="study_planner_api")
    first = draft(service, plan, "Secret thoughts")
    approve(service, plan, first)
    clock.advance(minutes=1)
    second = draft(service, plan)

    assert [log.log_id for log in service.history(plan)] == [second.log_id, first.log_id]
    assert "study_log_drafted" in caplog.text and "study_log_result" in caplog.text
    assert "Secret thoughts" not in caplog.text and TEXT.title not in caplog.text


def test_retrying_a_sent_log_returns_it(
    service: StudyLogService, plan: StudyPlan, tools: Tools
) -> None:
    sent = approve(service, plan, draft(service, plan))

    assert service.retry(plan, sent.log_id, LEARNER).issue_number == sent.issue_number
    assert tools.calls == ["create_study_log_issue"]


def test_a_retry_that_loses_a_race_returns_the_winner_s_state(
    service: StudyLogService, plan: StudyPlan, logs: FakeStudyLogRepository, tools: Tools
) -> None:
    tools.github.fail = "429"
    failed = approve(service, plan, draft(service, plan))
    logs.stale_reads = 1
    logs.force_status(failed.log_id, "sending")

    assert service.retry(plan, failed.log_id, LEARNER).status == "sending"
    assert tools.calls == ["create_study_log_issue"]


def test_an_unreachable_gateway_while_checking_creates_nothing(
    service: StudyLogService, plan: StudyPlan, tools: Tools, clock: Clock
) -> None:
    tools.github.fail = "timeout_before"
    unknown = approve(service, plan, draft(service, plan))
    clock.advance(seconds=61)

    def unreachable(tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        tools.calls.append(tool)
        raise ToolUnavailableError("down")

    tools.call_app_only = unreachable  # type: ignore[method-assign]
    still = service.retry(plan, unknown.log_id, LEARNER)

    assert still.status == "unknown" and still.failure_reason == "reconcile_failed"
    assert tools.calls[-1] == "find_study_log_issues"
