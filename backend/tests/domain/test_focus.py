"""Slice 5d: picking the focus topic from the goal, bounded and checked by code (AC-02)."""

import json
import threading
import time
from typing import Any

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.curricula import AWS_BEDROCK_AGENTCORE, AZURE_AI_FOUNDRY
from study_planner_api.explainer import ExplainerOutputError
from study_planner_api.focus import (
    ConverseFocusPicker,
    FocusChoice,
    FocusRequest,
    FocusResult,
    KeywordFocusPicker,
    StrandsFocusPicker,
    focus_request,
    focus_schema,
    pick_focus,
)
from tests.scripted_model import ScriptedModel, tool_call


class Picker:
    provider = "test"
    model_id = "test-model"
    method = "native"

    def __init__(self, choice: FocusChoice | None = None, error: Exception | None = None) -> None:
        self.choice, self.error, self.seen = choice, error, []

    def pick(self, request: FocusRequest, cancel: threading.Event) -> FocusResult:
        self.seen.append(request)
        if self.error:
            raise self.error
        assert self.choice is not None
        return FocusResult(self.choice, 700, 40)


def choose(topic: str, reason: str = "It matches the goal.") -> Picker:
    return Picker(FocusChoice(focus_topic_id=topic, reason=reason))


def test_the_request_lists_the_curated_topics_and_marks_the_goal_untrusted() -> None:
    request = focus_request("Learn AgentCore Gateway", AWS_BEDROCK_AGENTCORE)

    assert request.subject_name == "AWS Bedrock AgentCore"
    assert ("agentcore-gateway", "AgentCore Gateway") in request.topics
    assert len(request.topics) == 9


def test_the_schema_is_an_enum_of_topic_ids_with_no_extra_properties() -> None:
    schema = focus_schema(AZURE_AI_FOUNDRY)

    assert schema["additionalProperties"] is False
    assert schema["required"] == ["focus_topic_id", "reason"]
    enum = schema["properties"]["focus_topic_id"]["enum"]
    assert enum[-1] == "whole_subject" and "foundry-agent-service" in enum
    assert schema["properties"]["reason"] == {"type": "string"}


def test_a_valid_choice_becomes_the_focus(spans: InMemorySpanExporter) -> None:
    focus = pick_focus(
        "Learn AgentCore Gateway", AWS_BEDROCK_AGENTCORE, choose("agentcore-gateway"), 5
    )

    assert (focus.topic_id, focus.source, focus.method) == ("agentcore-gateway", "agent", "native")
    assert focus.reason == "It matches the goal." and focus.fallback_reason is None
    assert (focus.input_tokens, focus.output_tokens) == (700, 40)
    assert (focus.provider, focus.model_id) == ("test", "test-model")
    span = next(s for s in spans.get_finished_spans() if s.name == "focus.pick")
    assert span.attributes is not None
    assert span.attributes["focus.topic_id"] == "agentcore-gateway"
    assert span.attributes["focus.method"] == "native"


@pytest.mark.parametrize(
    ("picker", "reason"),
    [
        (choose("quantum-computing"), "focus_invalid"),
        (choose("agentcore-gateway", reason=""), "focus_invalid"),
        (choose("agentcore-gateway", reason="x" * 201), "focus_invalid"),
        (Picker(error=ExplainerOutputError("schema")), "focus_invalid"),
        (Picker(error=RuntimeError("throttled")), "focus_error"),
    ],
)
def test_a_bad_answer_or_an_error_falls_back_to_the_whole_subject(
    picker: Picker, reason: str
) -> None:
    focus = pick_focus("Learn AgentCore Gateway", AWS_BEDROCK_AGENTCORE, picker, 5)

    assert (focus.topic_id, focus.source, focus.fallback_reason) == (
        "whole_subject",
        "fallback",
        reason,
    )
    assert focus.reason


def test_a_slow_picker_falls_back_after_the_timeout() -> None:
    class Slow(Picker):
        def pick(self, request: FocusRequest, cancel: threading.Event) -> FocusResult:
            cancel.wait(2)
            time.sleep(0.01)
            raise RuntimeError("cancelled")

    focus = pick_focus("Learn AgentCore Gateway", AWS_BEDROCK_AGENTCORE, Slow(), 0.05)

    assert focus.fallback_reason == "focus_timeout"


@pytest.mark.parametrize(
    ("goal", "topic"),
    [
        ("Learn AgentCore Gateway", "agentcore-gateway"),
        ("Secure my agent's API keys with AgentCore Identity", "agentcore-identity"),
        ("Remember user preferences with memory", "agentcore-memory"),
        ("Learn AgentCore Gateway and deploy to Runtime", "agentcore-gateway"),
        ("Build and deploy a working agent", "whole_subject"),
        ("Understand MCP", "tools-and-mcp"),
    ],
)
def test_the_keyword_picker_matches_distinctive_title_words(goal: str, topic: str) -> None:
    focus = pick_focus(goal, AWS_BEDROCK_AGENTCORE, KeywordFocusPicker(), 5)

    assert focus.topic_id == topic
    assert (focus.source, focus.method, focus.provider) == ("keyword", "keyword", "fake")


class Converse:
    """A bedrock-runtime client double that records the request."""

    def __init__(self, text: str, stop: str = "end_turn") -> None:
        self.text, self.stop, self.requests = text, stop, []

    def converse(self, **request: Any) -> dict[str, Any]:
        self.requests.append(request)
        return {
            "output": {"message": {"content": [{"text": self.text}]}},
            "stopReason": self.stop,
            "usage": {"inputTokens": 640, "outputTokens": 38},
        }


def test_the_native_picker_sends_an_enum_schema_through_output_config() -> None:
    client = Converse(json.dumps({"focus_topic_id": "agentcore-memory", "reason": "Preferences."}))
    picker = ConverseFocusPicker(lambda: client, "deepseek.v3.2")

    result = picker.pick(
        focus_request("Remember preferences", AWS_BEDROCK_AGENTCORE), threading.Event()
    )

    assert result == FocusResult(
        FocusChoice(focus_topic_id="agentcore-memory", reason="Preferences."), 640, 38
    )
    request = client.requests[0]
    assert request["modelId"] == "deepseek.v3.2"
    assert "toolConfig" not in request
    text_format = request["outputConfig"]["textFormat"]
    assert text_format["type"] == "json_schema"
    schema = json.loads(text_format["structure"]["jsonSchema"]["schema"])
    assert schema == focus_schema(AWS_BEDROCK_AGENTCORE)
    assert "untrusted" in request["messages"][0]["content"][0]["text"]
    assert (picker.provider, picker.method) == ("bedrock", "native")


def test_the_native_picker_refuses_cut_off_or_unparsable_output() -> None:
    cut = ConverseFocusPicker(lambda: Converse('{"focus_topic_id": "agentcore', "max_tokens"), "m")
    junk = ConverseFocusPicker(lambda: Converse("not json"), "m")
    request = focus_request("g", AWS_BEDROCK_AGENTCORE)

    with pytest.raises(ExplainerOutputError, match="max_tokens"):
        cut.pick(request, threading.Event())
    with pytest.raises(ExplainerOutputError, match="not JSON"):
        junk.pick(request, threading.Event())


def test_the_strands_picker_uses_structured_output_on_the_same_model() -> None:
    model = ScriptedModel(
        [
            tool_call(
                "FocusChoice", {"focus_topic_id": "agentcore-gateway", "reason": "Gateway."}, "a"
            )
        ]
    )
    picker = StrandsFocusPicker(model, "bedrock", "us.amazon.nova-2-lite-v1:0")

    result = picker.pick(focus_request("Learn Gateway", AWS_BEDROCK_AGENTCORE), threading.Event())

    assert result.choice.focus_topic_id == "agentcore-gateway"
    assert (result.input_tokens, result.output_tokens) == (100, 20)
    assert picker.method == "strands"
    assert set(model.requests[0]["tools"]) == {"FocusChoice"}
