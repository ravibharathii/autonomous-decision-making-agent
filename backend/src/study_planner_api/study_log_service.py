"""The study log's state machine: draft, approve or reject, send once, retry safely (Slice 5b).

    awaiting_approval --approve--> sending --> sent | failed | unknown
    awaiting_approval --reject--> rejected;  --after 24 h--> expired
    failed (retryable) | unknown | sending (stale) --retry--> sending --> ... or reconciled

Every change is one conditional write of the log plus its append-only events, so two requests
can never both send, and the audit trail always matches the state.
"""

import logging
import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import uuid4

from opentelemetry import trace

from study_planner_api.domain import Curriculum, StudyPlan
from study_planner_api.guardrail import OFF, Guard, checked
from study_planner_api.study_log import (
    DRAFT_LIFETIME,
    FIND_LIMIT,
    LABEL,
    MAX_SENT_PER_DAY,
    RECONCILE_AFTER,
    SendOutcome,
    StudyLogDrafter,
    check_note,
    content_hash,
    draft_request,
    draft_text,
    has_marker,
    send_outcome,
    with_marker,
)
from study_planner_api.tool_gateway import ToolUnavailableError

CREATE_TOOL = "create_study_log_issue"
FIND_TOOL = "find_study_log_issues"
SYSTEM = "system"

logger = logging.getLogger("study_planner_api")
tracer = trace.get_tracer("study_planner_api")


@dataclass(frozen=True)
class LogEvent:
    """One append-only audit event."""

    sequence: int
    type: str  # drafted | approved | rejected | expired | sending | sent | failed | unknown
    #            | reconciled
    at: str
    actor: str  # the learner ID, "agent" or "system"
    content_sha256: str
    github_status: int | None = None
    issue_number: int | None = None
    reason: str | None = None


@dataclass(frozen=True)
class StudyLog:
    """A study log and its history."""

    log_id: str
    plan_id: str
    learner_id: str
    repository: str
    status: str
    title: str
    body: str  # exactly what is sent, marker included
    content_sha256: str
    source: str
    fallback_reason: str | None
    provider: str
    model_id: str
    prompt_version: str
    created_at: str
    expires_at: str
    sending_at: str | None = None
    issue_number: int | None = None
    issue_url: str | None = None
    failure_reason: str | None = None
    retryable: bool = False
    events: tuple[LogEvent, ...] = ()


class TransitionConflictError(RuntimeError):
    """The log was not in an expected status: another request changed it first."""


class StudyLogRepository(Protocol):
    """Port implemented by DynamoDB and the in-memory double."""

    def create(self, log: StudyLog) -> None:
        """Store a new log and its first event, only if the plan belongs to log.learner_id."""
        ...

    def get(self, plan_id: str, log_id: str) -> StudyLog | None:
        """One log with its events, or None."""
        ...

    def list(self, plan_id: str) -> list[StudyLog]:
        """The plan's logs, newest first."""
        ...

    def transition(
        self, log: StudyLog, expected: frozenset[str], events: tuple[LogEvent, ...]
    ) -> StudyLog:
        """Store log's status and fields, and append events after log.events, only if the stored
        status is in expected; otherwise raise TransitionConflictError."""
        ...


class AppTools(Protocol):
    """The app-only door of the tools port."""

    def offers(self, tool: str) -> bool: ...

    def call_app_only(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]: ...


class StudyLogError(Exception):
    """A request the state machine refuses; some carry the log to show."""

    def __init__(self, message: str, log: StudyLog | None = None) -> None:
        super().__init__(message)
        self.log = log


class PendingDraftError(StudyLogError):
    """A draft is already awaiting approval on this plan."""


class DailyLimitError(StudyLogError):
    """The plan already has MAX_SENT_PER_DAY logs sent today (UTC)."""


class LogNotFoundError(StudyLogError):
    """No such log on this plan."""


class HashMismatchError(StudyLogError):
    """The approval is for different text than the stored draft."""


class DraftExpiredError(StudyLogError):
    """The draft passed its expiry before it was approved."""


class NotRetryableError(StudyLogError):
    """The log is in a state that can never be (re)sent."""


class RetryTooSoonError(StudyLogError):
    """An unknown outcome is checked only RECONCILE_AFTER the send started."""

    def __init__(self, message: str, log: StudyLog, retry_after: int) -> None:
        super().__init__(message, log)
        self.retry_after = retry_after


class SendUnavailableError(StudyLogError):
    """The GitHub tools are not offered or the Gateway is unreachable: nothing was sent."""


def iso(moment: datetime) -> str:
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _parse(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.replace("Z", "+00:00"))


class StudyLogService:
    """Draft, decide and retry study logs for one process (repository, tools and drafter)."""

    def __init__(
        self,
        logs: StudyLogRepository,
        tools: Callable[[], AppTools],
        drafter: StudyLogDrafter | Callable[[StudyPlan], StudyLogDrafter],
        timeout_seconds: float,
        repository: str,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        new_id: Callable[[], str] = lambda: str(uuid4()),
        guard: Callable[[], Guard] = lambda: OFF,
    ) -> None:
        self._logs = logs
        self._guard = guard  # Slice 6b: the public issue fails closed
        self._tools = tools
        # One drafter, or the plan's own (Slice 5c: the plan's model drafts its log).
        self._drafter_for: Callable[[StudyPlan], StudyLogDrafter] = (
            (lambda _plan: drafter) if hasattr(drafter, "draft") else drafter  # type: ignore[assignment,return-value]
        )
        self._timeout = timeout_seconds
        self._repository = repository
        self._clock = clock
        self._new_id = new_id

    # --- reads ------------------------------------------------------------------------------

    def history(self, plan: StudyPlan) -> list[StudyLog]:
        return [self._effective(log) for log in self._logs.list(plan.plan_id)]

    def _effective(self, log: StudyLog) -> StudyLog:
        if log.status == "awaiting_approval" and self._clock() > _parse(log.expires_at):
            return replace(log, status="expired")
        return log

    def _get(self, plan: StudyPlan, log_id: str) -> StudyLog:
        log = self._logs.get(plan.plan_id, log_id)
        if log is None:
            raise LogNotFoundError("Study log was not found")
        return log

    # --- draft ------------------------------------------------------------------------------

    def draft(
        self, plan: StudyPlan, curriculum: Curriculum, learner_id: str, note: str | None
    ) -> StudyLog:
        guard = self._guard()
        if note:
            check_note(note, learner_id)
            note = checked(guard, "study_log.note", "INPUT", note, "note", fail_closed=True)
        now = self._clock()
        existing = self.history(plan)
        pending = next((log for log in existing if log.status == "awaiting_approval"), None)
        if pending is not None:
            raise PendingDraftError("A study log is already waiting for your approval", pending)
        if sum(self._sent_on(log) == now.date() for log in existing) >= MAX_SENT_PER_DAY:
            raise DailyLimitError(f"At most {MAX_SENT_PER_DAY} study logs per plan per day")
        with tracer.start_as_current_span("study_log.draft") as span:
            outcome = draft_text(
                draft_request(plan, curriculum, note),
                self._drafter_for(plan),
                learner_id,
                self._timeout,
            )
            # The issue is public: personal data masked, anything blocked never offered (6b).
            title = checked(
                guard, "study_log.draft", "OUTPUT", outcome.text.title, "study log", True
            )
            text = checked(guard, "study_log.draft", "OUTPUT", outcome.text.body, "study log", True)
            log_id = self._new_id()
            body = with_marker(text, log_id)
            digest = content_hash(title, body)
            log = StudyLog(
                log_id=log_id,
                plan_id=plan.plan_id,
                learner_id=learner_id,
                repository=self._repository,
                status="awaiting_approval",
                title=title,
                body=body,
                content_sha256=digest,
                source=outcome.source,
                fallback_reason=outcome.fallback_reason,
                provider=outcome.provider,
                model_id=outcome.model_id,
                prompt_version=outcome.prompt_version,
                created_at=iso(now),
                expires_at=iso(now + DRAFT_LIFETIME),
            )
            actor = "agent" if outcome.source == "agent" else SYSTEM
            log = replace(log, events=(LogEvent(1, "drafted", iso(now), actor, digest),))
            self._logs.create(log)
            span.set_attribute("study_log.id", log_id)
            span.set_attribute("study_log.source", outcome.source)
            span.set_attribute("study_log.fallback_reason", outcome.fallback_reason or "")
            span.set_attribute("study_log.input_tokens", outcome.input_tokens or 0)
            span.set_attribute("study_log.output_tokens", outcome.output_tokens or 0)
            span.set_attribute("study_log.title.content", log.title)
            span.set_attribute("study_log.body.content", log.body)
        logger.info(
            "study_log_drafted plan_id=%s log_id=%s source=%s fallback_reason=%s latency_ms=%s",
            plan.plan_id,
            log_id,
            outcome.source,
            outcome.fallback_reason,
            outcome.latency_ms,
        )
        return log

    @staticmethod
    def _sent_on(log: StudyLog) -> Any:
        sent = next((e for e in log.events if e.type in ("sent", "reconciled")), None)
        return _parse(sent.at).date() if sent else None

    # --- decide -----------------------------------------------------------------------------

    def decide(
        self, plan: StudyPlan, log_id: str, learner_id: str, decision: str, digest: str
    ) -> StudyLog:
        with tracer.start_as_current_span("study_log.decision") as span:
            span.set_attribute("study_log.id", log_id)
            span.set_attribute("study_log.decision", decision)
            log = self._get(plan, log_id)
            if log.status in ("sending", "sent", "failed", "unknown") and decision == "approve":
                return log  # already approved: never a second send
            if log.status != "awaiting_approval":
                raise NotRetryableError(f"This study log was {log.status}", log)
            if digest != log.content_sha256:
                raise HashMismatchError("This draft is not the one you approved", log)
            now = iso(self._clock())
            if self._effective(log).status == "expired":
                expired = self._move(
                    log, {"awaiting_approval"}, ("expired", SYSTEM), status="expired"
                )
                raise DraftExpiredError("This draft has expired. Draft a new one.", expired)
            if decision == "reject":
                return self._move(log, {"awaiting_approval"}, ("rejected", learner_id), "rejected")
            self._require(CREATE_TOOL)
            try:
                sending = self._move(
                    log,
                    {"awaiting_approval"},
                    ("approved", learner_id),
                    "sending",
                    then=("sending", SYSTEM),
                    sending_at=now,
                )
            except TransitionConflictError:
                span.set_attribute("study_log.race", "lost")
                return self._get(plan, log_id)
            return self._create(sending)

    # --- retry ------------------------------------------------------------------------------

    def retry(self, plan: StudyPlan, log_id: str, learner_id: str) -> StudyLog:
        with tracer.start_as_current_span("study_log.retry") as span:
            span.set_attribute("study_log.id", log_id)
            log = self._get(plan, log_id)
            if log.status == "sent":
                return log
            reconcile = log.status in ("unknown", "sending")
            if not (reconcile or (log.status == "failed" and log.retryable)):
                raise NotRetryableError("This study log cannot be sent again", log)
            if reconcile:
                wait = (
                    _parse(log.sending_at or log.created_at) + RECONCILE_AFTER - self._clock()
                ).total_seconds()
                if wait > 0:
                    raise RetryTooSoonError(
                        "GitHub may still be catching up. Try again shortly.",
                        log,
                        math.ceil(wait),
                    )
                self._require(FIND_TOOL)
            self._require(CREATE_TOOL)
            try:
                sending = self._move(
                    log,
                    {log.status},
                    ("sending", SYSTEM),
                    "sending",
                    sending_at=iso(self._clock()),
                    reason="retry",
                )
            except TransitionConflictError:
                return self._get(plan, log_id)
            if reconcile:
                return self._reconcile(sending)
            return self._create(sending)

    # --- sending ----------------------------------------------------------------------------

    def _require(self, tool: str) -> None:
        try:
            offered = self._tools().offers(tool)
        except ToolUnavailableError as error:
            raise SendUnavailableError("GitHub cannot be reached right now") from error
        if not offered:
            raise SendUnavailableError("Posting to GitHub is not available right now")

    def _create(self, log: StudyLog) -> StudyLog:
        try:
            result = self._tools().call_app_only(
                CREATE_TOOL, {"title": log.title, "body": log.body, "labels": [LABEL]}
            )
        except ToolUnavailableError:
            return self._finish(log, SendOutcome("unknown", reason="no_answer"))
        return self._finish(log, send_outcome(result))

    def _reconcile(self, log: StudyLog) -> StudyLog:
        try:
            found = self._tools().call_app_only(
                FIND_TOOL, {"labels": LABEL, "state": "all", "per_page": FIND_LIMIT}
            )
        except ToolUnavailableError:
            found = {"error": "unreachable"}
        if "error" in found:
            return self._finish(log, SendOutcome("unknown", reason="reconcile_failed"))
        issue = next(
            (item for item in found["items"] if has_marker(item.get("body"), log.log_id)), None
        )
        if issue is None:
            return self._create(log)
        outcome = SendOutcome("sent", issue["number"], issue["html_url"])
        return self._finish(log, outcome, event="reconciled")

    def _finish(self, log: StudyLog, outcome: SendOutcome, event: str | None = None) -> StudyLog:
        finished = self._move(
            log,
            {"sending"},
            (event or outcome.status, SYSTEM),
            outcome.status,
            issue_number=outcome.issue_number,
            issue_url=outcome.issue_url,
            failure_reason=outcome.reason,
            retryable=outcome.retryable,
            github_status=outcome.github_status,
            reason=outcome.reason,
        )
        with tracer.start_as_current_span("study_log.result") as span:
            span.set_attribute("study_log.id", log.log_id)
            span.set_attribute("study_log.status", outcome.status)
            span.set_attribute("study_log.github_status", outcome.github_status or 0)
            span.set_attribute("study_log.issue_number", outcome.issue_number or 0)
            span.set_attribute("study_log.reason", outcome.reason or "")
        logger.info(
            "study_log_result plan_id=%s log_id=%s status=%s github_status=%s reason=%s "
            "issue_number=%s",
            log.plan_id,
            log.log_id,
            outcome.status,
            outcome.github_status,
            outcome.reason,
            outcome.issue_number,
        )
        return finished

    def _move(
        self,
        log: StudyLog,
        expected: set[str],
        first: tuple[str, str],
        status: str,
        then: tuple[str, str] | None = None,
        github_status: int | None = None,
        reason: str | None = None,
        **changes: Any,
    ) -> StudyLog:
        """One conditional transition with one or two new events."""
        now = iso(self._clock())
        events: list[LogEvent] = []
        for kind, actor in (first, then) if then else (first,):
            event = LogEvent(
                sequence=len(log.events) + len(events) + 1,
                type=kind,
                at=now,
                actor=actor,
                content_sha256=log.content_sha256,
                github_status=github_status,
                issue_number=changes.get("issue_number"),
                reason=reason,
            )
            events.append(event)
        return self._logs.transition(
            replace(log, status=status, **changes), frozenset(expected), tuple(events)
        )
