"""Slice 4b: the next-best-activity decision, checked by deterministic rules (AC-01, AC-02)."""

import threading
from dataclasses import dataclass, field, replace

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.curricula import AWS_BEDROCK_AGENTCORE, AZURE_AI_FOUNDRY
from study_planner_api.domain import (
    Curriculum,
    PlanRequest,
    StudyPlan,
    TopicProgress,
)
from study_planner_api.explainer import (
    ExplainerOutputError,
    ExplainerOutputLimitError,
    ExplainerTurnLimitError,
)
from study_planner_api.next_activity import (
    PROMPT_VERSION,
    ActivityChoice,
    ChoiceRequest,
    ChooserResult,
    ProgressReader,
    eligible_topics,
    suggest_next_activity,
    topic_states,
    topic_title,
)
from study_planner_api.planner import create_plan


def plan_for(
    curriculum: Curriculum = AWS_BEDROCK_AGENTCORE, weekly_minutes: int = 120, **statuses: str
) -> StudyPlan:
    request = PlanRequest(curriculum.subject_id, "Ship an agent", weekly_minutes, 4)
    # AWS: the original five-topic chain (Slice 5d: the whole subject now has nine topics).
    focus = "agentcore-runtime" if curriculum is AWS_BEDROCK_AGENTCORE else "whole_subject"
    plan = create_plan(request, curriculum, "plan-1", "correlation-1", focus_topic_id=focus)
    progress = tuple(
        TopicProgress(topic.replace("_", "-"), status, "2026-11-21T00:00:00.000Z")
        for topic, status in statuses.items()
    )
    return replace(plan, progress=progress)


@dataclass
class StubChooser:
    """Returns a scripted choice (or raises), recording what it was asked."""

    choice: ActivityChoice | None = None
    error: Exception | None = None
    block: bool = False
    read_progress: bool = True
    provider: str = "stub"
    model_id: str = "stub-model"
    requests: list[ChoiceRequest] = field(default_factory=list)
    seen: list[list[dict[str, object]]] = field(default_factory=list)

    def choose(
        self, request: ChoiceRequest, cancel: threading.Event, progress: ProgressReader
    ) -> ChooserResult:
        self.requests.append(request)
        if self.read_progress:
            self.seen.append(progress())
        if self.block:
            cancel.wait(5)
            raise RuntimeError("cancelled")
        if self.error:
            raise self.error
        assert self.choice is not None
        return ChooserResult(self.choice, input_tokens=300, output_tokens=40, model_turns=2)


def suggest(
    plan: StudyPlan,
    chooser: StubChooser,
    curriculum: Curriculum = AWS_BEDROCK_AGENTCORE,
    memories: tuple[str, ...] = (),
    timeout: float = 5,
):  # type: ignore[no-untyped-def]
    return suggest_next_activity(plan, curriculum, chooser, memories, timeout)


def choice(topic_id: str, minutes: int = 60) -> ActivityChoice:
    return ActivityChoice(topic_id=topic_id, reason="It is next and fits.", minutes=minutes)


def test_topic_title_matches_the_page_label() -> None:
    assert topic_title("tools-and-mcp") == "Tools And Mcp"


def test_topic_states_carry_title_status_and_prerequisites() -> None:
    states = topic_states(plan_for(agent_fundamentals="done"), AWS_BEDROCK_AGENTCORE)

    assert states[0].topic_id == "agent-fundamentals"
    assert states[0].status == "done"
    assert states[1].status == "not_started"
    assert states[1].prerequisites == ("agent-fundamentals",)
    assert states[1].title == "Strands Fundamentals"


def test_prerequisites_outside_the_plan_are_ignored() -> None:
    plan = plan_for()
    partial = replace(plan, activities=plan.activities[1:2])

    states = topic_states(partial, AWS_BEDROCK_AGENTCORE)

    assert states[0].prerequisites == ()
    assert [state.topic_id for state in eligible_topics(states)] == ["strands-fundamentals"]


def test_only_topics_with_done_prerequisites_are_eligible() -> None:
    states = topic_states(plan_for(agent_fundamentals="in_progress"), AWS_BEDROCK_AGENTCORE)
    assert [state.topic_id for state in eligible_topics(states)] == ["agent-fundamentals"]

    states = topic_states(
        plan_for(AZURE_AI_FOUNDRY, agent_fundamentals="done", foundry_projects="done"),
        AZURE_AI_FOUNDRY,
    )
    assert [state.topic_id for state in eligible_topics(states)] == [
        "azure-openai-models",
        "foundry-agent-service",
    ]


def test_a_finished_plan_needs_no_model_call() -> None:
    done = {topic.topic_id.replace("-", "_"): "done" for topic in AWS_BEDROCK_AGENTCORE.topics}
    chooser = StubChooser(choice("agent-fundamentals"))

    result = suggest(plan_for(**done), chooser)

    assert result.plan_complete is True
    assert result.topic_id is None
    assert result.source == "rules"
    assert chooser.requests == []


def test_a_valid_agent_choice_is_accepted(spans: InMemorySpanExporter) -> None:
    chooser = StubChooser(choice("strands-fundamentals", minutes=90))

    result = suggest(
        plan_for(agent_fundamentals="done"), chooser, memories=("Prefers hands-on labs",)
    )

    assert result.plan_complete is False
    assert (result.topic_id, result.title) == ("strands-fundamentals", "Strands Fundamentals")
    assert (result.source, result.fallback_reason) == ("agent", None)
    assert result.reason == "It is next and fits."
    assert result.minutes == 90
    assert (result.input_tokens, result.output_tokens, result.model_turns) == (300, 40, 2)
    assert result.memory_records_used == 1
    assert (result.provider, result.model_id, result.prompt_version) == (
        "stub",
        "stub-model",
        PROMPT_VERSION,
    )
    assert result.latency_ms >= 0
    request = chooser.requests[0]
    assert request.goal == "Ship an agent"
    assert request.weekly_minutes == 120
    assert request.memories == ("Prefers hands-on labs",)
    assert request.subject_name == "AWS Bedrock AgentCore"
    check = next(s for s in spans.get_finished_spans() if s.name == "next_activity.rule_check")
    assert check.attributes is not None
    assert check.attributes["next_activity.source"] == "agent"
    assert check.attributes["next_activity.topic_id"] == "strands-fundamentals"
    assert check.attributes["next_activity.proposed_topic_id"] == "strands-fundamentals"


def test_the_progress_tool_shows_the_plan_and_is_traced(spans: InMemorySpanExporter) -> None:
    chooser = StubChooser(choice("strands-fundamentals"))

    suggest(plan_for(agent_fundamentals="done"), chooser)

    assert chooser.seen[0][0] == {
        "topic_id": "agent-fundamentals",
        "title": "Agent Fundamentals",
        "status": "done",
        "prerequisites": [],
        "suggested_minutes": None,
    }
    assert len(chooser.seen[0]) == 5
    read = next(s for s in spans.get_finished_spans() if s.name == "progress.read")
    assert read.attributes is not None
    assert read.attributes["progress.done"] == 1
    assert read.attributes["progress.topics"] == 5


@pytest.mark.parametrize(
    ("proposed", "minutes", "why"),
    [
        ("agent-fundamentals", 60, "already done"),
        ("bedrock-models", 60, "prerequisite not done"),
        ("not-in-this-plan", 60, "unknown topic"),
        ("strands-fundamentals", 121, "more than the weekly minutes"),
    ],
)
def test_a_choice_that_breaks_a_rule_falls_back(proposed: str, minutes: int, why: str) -> None:
    result = suggest(plan_for(agent_fundamentals="done"), StubChooser(choice(proposed, minutes)))

    assert (result.source, result.fallback_reason) == ("fallback", "rule_violation"), why
    assert result.topic_id == "strands-fundamentals"
    assert (
        result.reason == "Strands Fundamentals is next in your plan and its prerequisites are done."
    )
    assert result.minutes == 120


def test_fallback_minutes_never_exceed_the_activity_or_the_week() -> None:
    plan = plan_for(agent_fundamentals="done")
    activities = tuple(
        replace(activity, suggested_minutes=45 if activity.sequence == 2 else 300)
        for activity in plan.activities
    )
    plan = replace(plan, activities=activities)

    result = suggest(plan, StubChooser(error=RuntimeError("down")))

    assert (result.topic_id, result.minutes) == ("strands-fundamentals", 45)


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (ExplainerTurnLimitError("too many"), "turn_limit"),
        (ExplainerOutputError("bad schema"), "no_choice"),
        (ExplainerOutputLimitError("cut off"), "no_choice"),
        (RuntimeError("throttled"), "model_error"),
    ],
)
def test_agent_failures_fall_back_with_a_reason(error: Exception, reason: str) -> None:
    result = suggest(plan_for(), StubChooser(error=error))

    assert (result.source, result.fallback_reason) == ("fallback", reason)
    assert result.topic_id == "agent-fundamentals"
    assert (result.input_tokens, result.output_tokens, result.model_turns) == (None, None, None)


def test_a_slow_agent_is_cancelled_and_falls_back() -> None:
    chooser = StubChooser(block=True, read_progress=False)

    result = suggest(plan_for(), chooser, timeout=0.05)

    assert (result.source, result.fallback_reason) == ("fallback", "timeout")


def test_the_choice_schema_bounds_the_reason_and_minutes() -> None:
    with pytest.raises(ValueError):
        ActivityChoice(topic_id="x", reason="r" * 301, minutes=10)
    with pytest.raises(ValueError):
        ActivityChoice(topic_id="x", reason="ok", minutes=0)
