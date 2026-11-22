"""A GitHub study log, drafted by an agent and posted only after the learner approves it
(Slice 5b).

The model proposes text and nothing else: it has no tools and cannot post. Code checks the text,
the learner approves the exact text (bound by its SHA-256), and code sends that stored text once.
"""

import contextvars
import hashlib
import json
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated, Any, Protocol

from opentelemetry import trace
from pydantic import BaseModel, Field

from study_planner_api.domain import Curriculum, StudyPlan
from study_planner_api.explainer import (
    ExplainerOutputError,
    ExplainerOutputLimitError,
    ExplainerTurnLimitError,
)
from study_planner_api.planner import topics_of

PROMPT_VERSION = "study_log_v1"
TITLE_MAX_LENGTH = 80
BODY_MAX_LENGTH = 2000  # the OpenAPI target allows 2,100, which leaves room for the marker
NOTE_MAX_LENGTH = 280
DRAFT_LIFETIME = timedelta(hours=24)
MAX_SENT_PER_DAY = 3
RECONCILE_AFTER = timedelta(seconds=60)  # GitHub's issue list lags a create (spike, 5b)
MAX_DRAFTER_TURNS = 1
NEXT_TOPICS = 3
LABEL = "study-log"
MARKER = "study-log-id: "
FIND_LIMIT = 30

logger = logging.getLogger("study_planner_api")
tracer = trace.get_tracer("study_planner_api")

_MENTION = re.compile(r"(?<![A-Za-z0-9_.])@[A-Za-z0-9]")
_HTML = re.compile(r"<\s*/?\s*[A-Za-z!]")
_LINK = re.compile(r"(?i)\b(?:https?://|www\.)[^\s)>\]]+")


class StudyLogText(BaseModel):
    """Structured drafter output: the issue's title and body, before the marker is added."""

    title: Annotated[str, Field(min_length=1, max_length=TITLE_MAX_LENGTH)]
    body: Annotated[str, Field(min_length=1, max_length=BODY_MAX_LENGTH)]


class NoteRejectedError(ValueError):
    """The learner's note would put something unsafe in a public issue."""


@dataclass(frozen=True)
class DraftRequest:
    """Everything the drafter may see. Goal and note are untrusted learner text."""

    subject_name: str
    goal: str
    done: tuple[str, ...]
    next_up: tuple[str, ...]
    total_topics: int
    note: str | None
    links: tuple[str, ...]  # the plan's own citation and update links: the only links allowed


@dataclass(frozen=True)
class DrafterResult:
    """A schema-valid draft and the provider-reported usage."""

    text: StudyLogText
    input_tokens: int | None
    output_tokens: int | None


class StudyLogDrafter(Protocol):
    """Port implemented by the Strands drafter and the fake."""

    provider: str
    model_id: str

    def draft(self, request: DraftRequest, cancel: threading.Event) -> DrafterResult:
        """Return one schema-valid title and body."""
        ...


@dataclass(frozen=True)
class DraftOutcome:
    """The text to show the learner, and how it was produced."""

    text: StudyLogText
    source: str  # agent | template
    fallback_reason: str | None
    provider: str
    model_id: str
    prompt_version: str
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class SendOutcome:
    """What a GitHub answer means for the log."""

    status: str  # sent | failed | unknown
    issue_number: int | None = None
    issue_url: str | None = None
    github_status: int | None = None
    reason: str | None = None
    retryable: bool = False


def draft_request(plan: StudyPlan, curriculum: Curriculum, note: str | None) -> DraftRequest:
    """Build the drafter's input from the plan's latest version and its progress."""
    statuses = {progress.topic_id: progress.status for progress in plan.progress}
    titles = {topic.topic_id: topic.title for topic in topics_of(plan, curriculum)}
    done = tuple(titles[a.topic_id] for a in plan.activities if statuses.get(a.topic_id) == "done")
    remaining = [titles[a.topic_id] for a in plan.activities if statuses.get(a.topic_id) != "done"]
    links = {c.official_url for a in plan.activities for c in a.citations}
    links |= {u.url for a in plan.activities for u in a.updates}
    return DraftRequest(
        subject_name=curriculum.display_name,
        goal=plan.goal,
        done=done,
        next_up=tuple(remaining[:NEXT_TOPICS]),
        total_topics=len(plan.activities),
        note=note,
        links=tuple(sorted(links)),
    )


def unsafe_reason(text: str, learner_id: str, allowed_links: tuple[str, ...]) -> str | None:
    """Why this text must not go into a public issue, or None when it may."""
    if _MENTION.search(text):
        return "mention"  # would notify real GitHub users
    if _HTML.search(text):
        return "html"
    for link in _LINK.findall(text):
        if link.rstrip(".,;:!?") not in allowed_links:
            return "link"
    if learner_id and learner_id.lower() in text.lower():
        return "learner_id"
    return None


def check_note(note: str, learner_id: str) -> None:
    """Reject an unsafe note before any model call (AC-03): no links at all in a note."""
    reason = unsafe_reason(note, learner_id, ())
    if reason:
        raise NoteRejectedError(reason)


def with_marker(body: str, log_id: str) -> str:
    """Append the idempotency marker that a retry looks for (AC-05)."""
    return f"{body}\n\n---\n{MARKER}{log_id}"


def has_marker(body: str | None, log_id: str) -> bool:
    return body is not None and f"{MARKER}{log_id}" in (line.strip() for line in body.splitlines())


def content_hash(title: str, body: str) -> str:
    """The SHA-256 the learner's approval must repeat: it binds approval to this exact text."""
    canonical = json.dumps({"title": title, "body": body}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


def template_text(request: DraftRequest) -> StudyLogText:
    """The deterministic fallback. Learner text is included only when it is safe."""
    lines = [f"Subject: {request.subject_name}"]
    if unsafe_reason(request.goal, "", ()) is None:
        lines.append(f"Goal: {request.goal}")
    lines.append(f"Progress: {len(request.done)} of {request.total_topics} topics done.")
    if request.done:
        lines.append("Done: " + ", ".join(request.done) + ".")
    if request.next_up:
        lines.append("Next: " + ", ".join(request.next_up) + ".")
    if request.note:
        lines.append(f"Note: {request.note}")
    title = f"Study log: {len(request.done)} of {request.total_topics} topics done"
    return StudyLogText(title=title, body="\n".join(lines)[:BODY_MAX_LENGTH])


def draft_text(
    request: DraftRequest, drafter: StudyLogDrafter, learner_id: str, timeout_seconds: float
) -> DraftOutcome:
    """Ask the drafter once; use its text only if every check passes, else the template."""
    started = time.perf_counter()
    result, failure = _ask(drafter, request, timeout_seconds)
    with tracer.start_as_current_span("study_log.check") as span:
        text = template_text(request)
        if result is not None:
            reason = unsafe_reason(
                f"{result.text.title}\n{result.text.body}", learner_id, request.links
            )
            if reason is None:
                text = result.text
            else:
                failure = "unsafe_draft"
                span.set_attribute("study_log.unsafe", reason)
        source = "agent" if failure is None else "template"
        span.set_attribute("study_log.source", source)
        if failure:
            span.set_attribute("study_log.fallback_reason", failure)
    return DraftOutcome(
        text=text,
        source=source,
        fallback_reason=failure,
        provider=drafter.provider,
        model_id=drafter.model_id,
        prompt_version=PROMPT_VERSION,
        latency_ms=round((time.perf_counter() - started) * 1000),
        input_tokens=result.input_tokens if result else None,
        output_tokens=result.output_tokens if result else None,
    )


def _ask(
    drafter: StudyLogDrafter, request: DraftRequest, timeout_seconds: float
) -> tuple[DrafterResult | None, str | None]:
    cancel = threading.Event()
    executor = ThreadPoolExecutor(max_workers=1)

    def call() -> DrafterResult:
        with tracer.start_as_current_span("drafter.call"):
            return drafter.draft(request, cancel)

    try:
        context = contextvars.copy_context()
        return executor.submit(context.run, call).result(timeout_seconds), None
    except FutureTimeoutError:
        cancel.set()
        return None, "timeout"
    except ExplainerTurnLimitError:
        return None, "turn_limit"
    except (ExplainerOutputError, ExplainerOutputLimitError):
        return None, "no_draft"
    except Exception as error:
        logger.warning("drafter_error error_type=%s", type(error).__name__)
        return None, "model_error"
    finally:
        executor.shutdown(wait=False)


_FAILED = {
    401: ("credential_invalid", False),
    403: ("not_permitted", False),
    404: ("not_permitted", False),
    422: ("rejected_by_github", False),
    429: ("rate_limited", True),
}


def send_outcome(result: dict[str, Any]) -> SendOutcome:
    """Read the create tool's answer. Anything we cannot be sure of is `unknown`, so a retry
    looks for the issue before it could create a second one."""
    number, url = result.get("number"), result.get("html_url")
    if "error" not in result and isinstance(number, int) and isinstance(url, str):
        return SendOutcome("sent", issue_number=number, issue_url=url)
    status = result.get("status")
    if not isinstance(status, int):
        return SendOutcome("unknown", reason="no_status")
    if status in _FAILED:
        reason, retryable = _FAILED[status]
        return SendOutcome("failed", github_status=status, reason=reason, retryable=retryable)
    return SendOutcome("unknown", github_status=status, reason="github_error")
