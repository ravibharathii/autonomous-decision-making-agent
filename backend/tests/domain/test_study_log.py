"""Slice 5b: drafting and checking a study log, and reading GitHub's answer (AC-03, AC-04)."""

import threading
import time
from dataclasses import replace

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.curricula import AWS_BEDROCK_AGENTCORE
from study_planner_api.domain import AwsUpdate, Citation, PlanRequest, TopicProgress
from study_planner_api.explainer import ExplainerOutputError, ExplainerTurnLimitError
from study_planner_api.planner import create_plan
from study_planner_api.study_log import (
    BODY_MAX_LENGTH,
    DrafterResult,
    DraftRequest,
    NoteRejectedError,
    StudyLogText,
    check_note,
    content_hash,
    draft_request,
    draft_text,
    has_marker,
    send_outcome,
    template_text,
    unsafe_reason,
    with_marker,
)

LEARNER = "9b2f1c3e-0000-4000-8000-000000000001"
CITATION = Citation("c1", "s1", "Runtime", "https://docs.aws.amazon.com/runtime", "2026-11")
UPDATE = AwsUpdate("u1", "Runtime news", "https://aws.amazon.com/new/runtime", "2026-11-20")


def plan_with_progress():  # type: ignore[no-untyped-def]
    plan = create_plan(
        PlanRequest("aws-bedrock-agentcore", "Ship an agent", 120, 4),
        AWS_BEDROCK_AGENTCORE,
        "p1",
        "corr",
    )
    first, *rest = plan.activities
    first = replace(first, citations=(CITATION,), updates=(UPDATE,))
    return replace(
        plan,
        activities=(first, *rest),
        learner_id=LEARNER,
        progress=(TopicProgress(first.topic_id, "done", "2026-11-22T10:00:00.000Z"),),
    )


def request(note: str | None = None) -> DraftRequest:
    return draft_request(plan_with_progress(), AWS_BEDROCK_AGENTCORE, note)


def test_the_request_holds_progress_links_and_the_note() -> None:
    built = request("Felt good")

    assert built.subject_name == AWS_BEDROCK_AGENTCORE.display_name
    assert built.goal == "Ship an agent"
    assert len(built.done) == 1 and built.total_topics == len(AWS_BEDROCK_AGENTCORE.topics)
    assert 1 <= len(built.next_up) <= 3
    assert set(built.links) == {CITATION.official_url, UPDATE.url}
    assert built.note == "Felt good"


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("Thanks @octocat for the help", "mention"),
        ("@team/devs please review", "mention"),
        ("A <script>alert(1)</script> test", "html"),
        ("See <a href='x'>this</a>", "html"),
        ("Read https://evil.example/phish now", "link"),
        ("Read www.evil.example now", "link"),
        (f"My id is {LEARNER.upper()}", "learner_id"),
    ],
)
def test_unsafe_text_is_named(text: str, reason: str) -> None:
    assert unsafe_reason(text, LEARNER, ("https://docs.aws.amazon.com/runtime",)) == reason


@pytest.mark.parametrize(
    "text",
    [
        "Done: Runtime. Next: Memory. 2 < 3 topics left.",
        "Mail me at learner@example.com",
        "Source: https://docs.aws.amazon.com/runtime.",
        "[Runtime](https://docs.aws.amazon.com/runtime)",
    ],
)
def test_safe_text_passes(text: str) -> None:
    assert unsafe_reason(text, LEARNER, ("https://docs.aws.amazon.com/runtime",)) is None


def test_a_note_is_checked_with_no_links_allowed() -> None:
    check_note("Week went well", LEARNER)
    with pytest.raises(NoteRejectedError, match="link"):
        check_note("see https://docs.aws.amazon.com/runtime", LEARNER)


def test_the_marker_and_the_hash_bind_the_exact_text() -> None:
    body = with_marker("Body", "log-1")

    assert body == "Body\n\n---\nstudy-log-id: log-1"
    assert has_marker(body, "log-1")
    assert not has_marker(body, "log-2")
    assert not has_marker(None, "log-1")
    assert not has_marker("xstudy-log-id: log-1", "log-1")
    assert content_hash("T", body) == content_hash("T", body)
    assert content_hash("T", body) != content_hash("T", body + " ")
    assert len(content_hash("T", body)) == 64


def test_the_template_is_safe_even_when_the_goal_is_not() -> None:
    unsafe_goal = replace(request("Felt good"), goal="Ping @octocat <b>now</b>")

    text = template_text(unsafe_goal)

    assert text.title.startswith("Study log:") and len(text.title) <= 80
    assert "@octocat" not in text.body and "Felt good" in text.body
    assert unsafe_reason(text.title + "\n" + text.body, LEARNER, ()) is None
    assert "Ship an agent" in template_text(request()).body


class Drafter:
    provider = "test"
    model_id = "test-drafter"

    def __init__(self, text: StudyLogText | None = None, error: Exception | None = None) -> None:
        self.text, self.error, self.seen = text, error, []

    def draft(self, request: DraftRequest, cancel: threading.Event) -> DrafterResult:
        self.seen.append(request)
        if self.error:
            raise self.error
        assert self.text is not None
        return DrafterResult(self.text, 900, 200)


def test_a_safe_agent_draft_is_used(spans: InMemorySpanExporter) -> None:
    good = StudyLogText(title="Week 1: Runtime done", body="Runtime is done. Memory is next.")

    outcome = draft_text(request(), Drafter(good), LEARNER, 5)

    assert outcome.text == good and outcome.source == "agent" and outcome.fallback_reason is None
    assert (outcome.input_tokens, outcome.output_tokens) == (900, 200)
    assert outcome.provider == "test" and outcome.prompt_version == "study_log_v1"
    span = next(s for s in spans.get_finished_spans() if s.name == "study_log.check")
    assert span.attributes is not None and span.attributes["study_log.source"] == "agent"


@pytest.mark.parametrize(
    ("drafter", "reason"),
    [
        (Drafter(StudyLogText(title="Hi @octocat", body="Done.")), "unsafe_draft"),
        (Drafter(error=ExplainerOutputError("schema")), "no_draft"),
        (Drafter(error=ExplainerTurnLimitError("turns")), "turn_limit"),
        (Drafter(error=RuntimeError("boom")), "model_error"),
    ],
)
def test_a_failed_or_unsafe_draft_becomes_the_template(drafter: Drafter, reason: str) -> None:
    outcome = draft_text(request(), drafter, LEARNER, 5)

    assert outcome.source == "template" and outcome.fallback_reason == reason
    assert outcome.text == template_text(request())


def test_a_slow_drafter_times_out_into_the_template() -> None:
    class Slow(Drafter):
        def draft(self, request: DraftRequest, cancel: threading.Event) -> DrafterResult:
            cancel.wait(2)
            time.sleep(0.01)
            raise RuntimeError("cancelled")

    outcome = draft_text(request(), Slow(), LEARNER, 0.05)

    assert outcome.fallback_reason == "timeout"


def test_the_body_limit_leaves_room_for_the_marker() -> None:
    long_body = "x" * BODY_MAX_LENGTH
    assert len(with_marker(long_body, "8" * 36)) <= 2100


@pytest.mark.parametrize(
    ("result", "expected"),
    [
        (
            {"number": 4, "html_url": "https://github.com/o/r/issues/4"},
            ("sent", 4, "https://github.com/o/r/issues/4", None, None, False),
        ),
        ({"error": "x", "status": 401}, ("failed", None, None, 401, "credential_invalid", False)),
        ({"error": "x", "status": 403}, ("failed", None, None, 403, "not_permitted", False)),
        ({"error": "x", "status": 404}, ("failed", None, None, 404, "not_permitted", False)),
        ({"error": "x", "status": 422}, ("failed", None, None, 422, "rejected_by_github", False)),
        ({"error": "x", "status": 429}, ("failed", None, None, 429, "rate_limited", True)),
        ({"error": "x", "status": 502}, ("unknown", None, None, 502, "github_error", False)),
        ({"error": "internal"}, ("unknown", None, None, None, "no_status", False)),
        ({"number": "4"}, ("unknown", None, None, None, "no_status", False)),
    ],
)
def test_github_answers_map_to_a_state(
    result: dict[str, object], expected: tuple[object, ...]
) -> None:
    outcome = send_outcome(result)

    assert (
        outcome.status,
        outcome.issue_number,
        outcome.issue_url,
        outcome.github_status,
        outcome.reason,
        outcome.retryable,
    ) == expected


def test_the_template_with_nothing_done_and_with_everything_done() -> None:
    nothing = template_text(replace(request(), done=()))
    everything = template_text(replace(request(), next_up=()))

    assert "Done:" not in nothing.body and "Next:" in nothing.body
    assert "Next:" not in everything.body and "Done:" in everything.body
