"""Slice 4b: the real Strands loop for the next-activity choice, driven by a scripted model."""

import json
import threading
from typing import Any

import pytest
from strands import Agent
from strands.models.ollama import OllamaModel

from study_planner_api.explainer import ExplainerTurnLimitError
from study_planner_api.fake_chooser import FAILURE_MARKER, RULE_BREAK_MARKER, FakeActivityChooser
from study_planner_api.next_activity import (
    MAX_PROGRESS_READS,
    ChoiceRequest,
    ProgressReader,
    TopicState,
)
from study_planner_api.strands_chooser import (
    PROGRESS_LIMIT_MESSAGE,
    StrandsActivityChooser,
    load_prompt,
)
from study_planner_api.strands_explainer import LoopLimits
from tests.scripted_model import ScriptedModel, tool_call

STATES = (
    TopicState("basics", "Basics", "done", (), 60),
    TopicState("advanced", "Advanced", "not_started", ("basics",), 200),
    TopicState("expert", "Expert", "not_started", ("advanced",), None),
)
REQUEST = ChoiceRequest(
    subject_name="Test Subject",
    goal="Deploy an agent",
    weekly_minutes=90,
    memories=("Prefers short hands-on labs",),
)


def read_progress(call_id: str) -> dict[str, Any]:
    return tool_call("get_plan_progress", {}, call_id)


def answer(topic_id: str = "advanced", minutes: int = 45) -> dict[str, Any]:
    return tool_call(
        "ActivityChoice",
        {"topic_id": topic_id, "reason": "Basics is done.", "minutes": minutes},
        "answer",
    )


def run(turns: list[Any], request: ChoiceRequest = REQUEST):  # type: ignore[no-untyped-def]
    model = ScriptedModel(turns)
    chooser = StrandsActivityChooser(model, "scripted", "scripted-model")
    progress = ProgressReader(STATES)
    return chooser.choose(request, threading.Event(), progress), model, progress


def test_the_model_reads_progress_then_chooses() -> None:
    result, model, progress = run([read_progress("p1"), answer()])

    assert result.choice.topic_id == "advanced"
    assert result.choice.minutes == 45
    assert (result.input_tokens, result.output_tokens, result.model_turns) == (200, 40, 2)
    assert progress.reads == 1
    shown = json.loads(
        model.requests[1]["messages"][-1]["content"][0]["toolResult"]["content"][0]["text"]
    )
    assert [topic["topic_id"] for topic in shown["topics"]] == ["basics", "advanced", "expert"]
    assert "data" in shown["note"]


def test_the_prompt_carries_goal_minutes_and_memories_as_untrusted_data() -> None:
    _, model, _ = run([read_progress("p1"), answer()])

    first = model.requests[0]
    assert first["system_prompt"] == load_prompt()
    assert set(first["tools"]) == {"get_plan_progress", "ActivityChoice"}
    text = first["messages"][0]["content"][0]["text"]
    payload = json.loads(text[text.index("{") :])
    assert payload == {
        "subject": "Test Subject",
        "learner_goal": "Deploy an agent",
        "weekly_minutes": 90,
        "learner_preferences": ["Prefers short hands-on labs"],
    }
    assert "untrusted" in text


def test_progress_reads_past_the_limit_are_cancelled() -> None:
    turns = [read_progress(f"p{n}") for n in range(MAX_PROGRESS_READS + 1)]
    result, model, progress = run([turns, answer()])

    assert progress.reads == MAX_PROGRESS_READS
    results = model.requests[1]["messages"][-1]["content"]
    assert PROGRESS_LIMIT_MESSAGE in json.dumps(results)
    assert result.model_turns == 2


def test_a_model_that_keeps_going_is_stopped_at_the_turn_limit() -> None:
    with pytest.raises(ExplainerTurnLimitError):
        run([read_progress("p1"), read_progress("p2"), read_progress("p3"), answer()])


def test_the_default_agent_has_the_versioned_prompt_and_one_tool() -> None:
    model = OllamaModel("http://localhost:11434", model_id="m")
    chooser = StrandsActivityChooser(model, "ollama", "m")

    agent = chooser.build_agent(ProgressReader(STATES), LoopLimits())

    assert isinstance(agent, Agent)
    assert agent.tool_names == ["get_plan_progress"]
    prompt = load_prompt()
    assert prompt.startswith("# next_activity_v1")
    assert "exactly one" in prompt and "untrusted" in prompt
    assert "prerequisites" in prompt and "weekly_minutes" in prompt


def test_the_fake_chooser_follows_the_rules_and_mentions_memory() -> None:
    progress = ProgressReader(STATES)

    result = FakeActivityChooser().choose(REQUEST, threading.Event(), progress)

    assert result.choice.topic_id == "advanced"
    assert result.choice.minutes == 90
    assert "Prefers short hands-on labs" in result.choice.reason
    assert progress.reads == 1


def test_the_fake_chooser_without_memories_and_with_short_activities() -> None:
    states = (TopicState("basics", "Basics", "in_progress", (), 30),)
    request = ChoiceRequest("S", "Goal", 90, ())

    result = FakeActivityChooser().choose(request, threading.Event(), ProgressReader(states))

    assert (result.choice.topic_id, result.choice.minutes) == ("basics", 30)
    assert "remember" not in result.choice.reason


def test_the_fake_chooser_can_fail_or_break_the_rules_on_request() -> None:
    chooser = FakeActivityChooser()
    with pytest.raises(RuntimeError):
        chooser.choose(
            ChoiceRequest("S", f"x {FAILURE_MARKER}", 90, ()),
            threading.Event(),
            ProgressReader(STATES),
        )
    broken = chooser.choose(
        ChoiceRequest("S", f"x {RULE_BREAK_MARKER}", 90, ()),
        threading.Event(),
        ProgressReader(STATES),
    )
    assert broken.choice.topic_id == "expert"
