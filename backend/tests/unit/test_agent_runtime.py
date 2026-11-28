"""Slice 7: the Strands agents run in AgentCore Runtime; the API calls them with the same
requests and gets the same results, so its checks and fallbacks are unchanged (AC-01, AC-02)."""

import io
import json
import threading
from typing import Any

import pytest
from opentelemetry import trace

from study_planner_api import agent_runtime
from study_planner_api.agent_runtime import (
    SESSION,
    RuntimeAgentError,
    RuntimeChooser,
    RuntimeClient,
    RuntimeDrafter,
    RuntimeExplainer,
    dispatch,
    learner_session,
    session_id,
)
from study_planner_api.explainer import (
    ActivityExplanation,
    CourseSearch,
    ExplainerOutputError,
    ExplainerResult,
    ExplainerTurnLimitError,
    ExplanationRequest,
    PlanExplanation,
    RetrievalError,
    UpdatesLookup,
)
from study_planner_api.fake_chooser import FakeActivityChooser
from study_planner_api.fake_drafter import FakeStudyLogDrafter
from study_planner_api.next_activity import ChoiceRequest, ProgressReader, TopicState
from study_planner_api.providers import ModelAgents
from study_planner_api.study_log import DraftRequest
from tests.doubles import FakeRetriever, chunk, material_service

REQUEST = ExplanationRequest(
    subject_name="AWS Bedrock AgentCore",
    goal="Deploy my agent",
    topic_ids=("basics", "runtime"),
    weekly_minutes=180,
    target_weeks=4,
    topic_titles=("Basics", "Runtime"),
)
STATES = (
    TopicState("basics", "Basics", "done", (), 60),
    TopicState("runtime", "Runtime", "not_started", ("basics",), 120),
)


class SearchingExplainer:
    """Searches once and looks up updates once, then answers (or raises)."""

    provider, model_id = "bedrock", "us.anthropic.claude-haiku-4-5-20251001-v1:0"

    def __init__(self, outcome: Exception | None = None) -> None:
        self.outcome = outcome
        self.seen: list[tuple[Any, Any]] = []

    def explain(
        self,
        request: ExplanationRequest,
        cancel: threading.Event,
        search: CourseSearch | None,
        updates: UpdatesLookup | None = None,
    ) -> ExplainerResult:
        self.seen.append((search, updates))
        if search is not None:
            search("runtime")
        if updates is not None:
            updates("runtime")
        if self.outcome:
            raise self.outcome
        answer = PlanExplanation(
            activities=[
                ActivityExplanation(
                    topic_id="basics", explanation="Basics first.", weight=1, citations=["c1"]
                ),
                ActivityExplanation(topic_id="runtime", explanation="Then Runtime.", weight=2),
            ]
        )
        return ExplainerResult(answer, 300, 40, model_turns=3)


class Tools:
    def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        update = {
            "update_id": "u1",
            "title": "New",
            "url": "https://aws.amazon.com/x",
            "published": "2026-11-01",
        }
        return {"results": [update]}


def agents(explainer: Any = None) -> ModelAgents:
    return ModelAgents(
        explainer or SearchingExplainer(), FakeActivityChooser(), FakeStudyLogDrafter()
    )


def run(payload: dict[str, Any], explainer: Any = None) -> dict[str, Any]:
    material = material_service(FakeRetriever([chunk("c1")]), ["aws-bedrock-agentcore"])
    return dispatch(payload, lambda model: agents(explainer), lambda: material, Tools)


def explain_payload(
    subject_id: str | None = "aws-bedrock-agentcore", updates: bool = True
) -> dict[str, Any]:
    material = material_service(FakeRetriever([]), ["aws-bedrock-agentcore"])
    search = CourseSearch(material, subject_id) if subject_id else None
    lookup = UpdatesLookup(Tools()) if updates and search else None
    return agent_runtime.explain_payload("m", REQUEST, search, lookup)


# --- AC-01: the Runtime side ------------------------------------------------------------------


def test_explain_runs_the_agent_with_a_search_bound_to_the_subject() -> None:
    answer = run(explain_payload())

    assert answer["explanation"]["activities"][0]["citations"] == ["c1"]
    assert (answer["input_tokens"], answer["output_tokens"], answer["model_turns"]) == (300, 40, 3)
    assert answer["searches"] == 1 and answer["search_failed"] is False
    assert [c["chunk_id"] for c in answer["retrieved"]] == ["c1"]
    assert answer["updates"] == [
        {
            "update_id": "u1",
            "title": "New",
            "url": "https://aws.amazon.com/x",
            "published": "2026-11-01",
        }
    ]
    assert (answer["lookups"], answer["updates_failed"]) == (1, False)


def test_a_generated_subject_gets_no_tools() -> None:
    explainer = SearchingExplainer()

    answer = run(explain_payload(subject_id=None), explainer)

    assert (
        explainer.seen == [(None, None)] and answer["searches"] == 0 and answer["retrieved"] == []
    )


def test_agent_errors_travel_by_name_with_the_search_state() -> None:
    failed = run(explain_payload(), SearchingExplainer(ExplainerTurnLimitError()))

    assert failed["error"] == "ExplainerTurnLimitError"
    assert failed["searches"] == 1 and failed["retrieved"]  # the API still needs them
    assert run({"agent": "nope", "model_id": "m"})["error"] == "UnknownAgent"
    assert run({"model_id": "m"})["error"] == "KeyError"


def test_a_slow_agent_is_cancelled_and_reported(monkeypatch: pytest.MonkeyPatch) -> None:
    class Slow(SearchingExplainer):
        def explain(
            self, request: Any, cancel: threading.Event, search: Any, updates: Any = None
        ) -> Any:
            cancel.wait(1)
            return super().explain(request, cancel, search, updates)

    payload = {**explain_payload(), "timeout_seconds": 0.01}

    assert run(payload, Slow())["error"] == "TimeoutError"


def test_choose_reads_the_progress_snapshot_and_draft_writes_a_log() -> None:
    choice_payload = agent_runtime.choose_payload(
        "m", ChoiceRequest("AgentCore", "Deploy", 180, ("short labs",)), ProgressReader(STATES)
    )
    chosen = run(choice_payload)
    assert chosen["choice"]["topic_id"] == "runtime" and chosen["reads"] >= 1

    draft = DraftRequest("AgentCore", "Deploy", ("Basics",), ("Runtime",), 2, None, ())
    drafted = run(agent_runtime.draft_payload("m", draft))
    assert drafted["text"]["title"]


# --- AC-01, AC-02: the API side ---------------------------------------------------------------


class Body(io.BytesIO):
    pass


class Agentcore:
    def __init__(self, answer: dict[str, Any] | Exception) -> None:
        self.answer = answer
        self.calls: list[dict[str, Any]] = []

    def invoke_agent_runtime(self, **request: Any) -> dict[str, Any]:
        self.calls.append(request)
        if isinstance(self.answer, Exception):
            raise self.answer
        return {"response": Body(json.dumps(self.answer).encode()), "statusCode": 200}


def client_for(answer: dict[str, Any] | Exception) -> tuple[RuntimeClient, Agentcore]:
    fake = Agentcore(answer)
    return RuntimeClient(lambda: fake, "arn:aws:bedrock-agentcore:us-east-2:1:runtime/agents"), fake


def test_the_client_names_the_runtime_a_learner_session_and_the_trace() -> None:
    client, fake = client_for({"ok": True})
    token = SESSION.set(learner_session("learner-1"))
    try:
        with trace.get_tracer("test").start_as_current_span("request"):
            assert client.invoke({"agent": "draft"}) == {"ok": True}
    finally:
        SESSION.reset(token)

    call = fake.calls[0]
    assert call["agentRuntimeArn"].endswith("runtime/agents")
    assert call["runtimeSessionId"] == learner_session("learner-1")
    assert len(call["runtimeSessionId"]) >= 33 and "learner-1" not in call["runtimeSessionId"]
    sent = json.loads(call["payload"])
    assert sent["agent"] == "draft"
    # The trace context also travels in the payload: the Runtime reads it there (Slice 7).
    assert sent["traceparent"] == call["traceParent"] and call["traceParent"].startswith("00-")
    assert call["contentType"] == "application/json"


def test_without_a_learner_each_call_gets_its_own_session() -> None:
    assert session_id() != session_id() and len(session_id()) >= 33
    assert learner_session("a") != learner_session("b")
    client, fake = client_for({})
    client.invoke({})
    assert "traceParent" not in fake.calls[0]  # no span, nothing to continue


def test_the_explainer_fills_the_api_s_search_so_citation_checks_run_unchanged() -> None:
    answer = run(explain_payload())
    client, _ = client_for(answer)
    material = material_service(FakeRetriever([]), ["aws-bedrock-agentcore"])
    search = CourseSearch(material, "aws-bedrock-agentcore")
    updates = UpdatesLookup(Tools())

    result = RuntimeExplainer(client, "m").explain(REQUEST, threading.Event(), search, updates)

    assert result.explanation.activities[0].citations == ["c1"] and result.model_turns == 3
    assert list(search.retrieved) == ["c1"] and search.searches == 1
    assert list(updates.returned) == ["u1"] and updates.lookups == 1
    assert RuntimeExplainer(client, "m").provider == "bedrock"


def test_runtime_errors_become_the_usual_exceptions() -> None:
    failed = run(explain_payload(), SearchingExplainer(RetrievalError()))
    failed["search_failed"] = True
    client, _ = client_for(failed)
    search = CourseSearch(material_service(FakeRetriever([])), "aws-bedrock-agentcore")

    with pytest.raises(RetrievalError):
        RuntimeExplainer(client, "m").explain(REQUEST, threading.Event(), search)
    assert search.failed

    with pytest.raises(ExplainerOutputError):
        RuntimeExplainer(client_for({"error": "ExplainerOutputError"})[0], "m").explain(
            REQUEST, threading.Event(), None
        )
    with pytest.raises(RuntimeAgentError, match="ThrottlingException"):
        RuntimeExplainer(client_for({"error": "ThrottlingException"})[0], "m").explain(
            REQUEST, threading.Event(), None
        )


def test_the_chooser_and_drafter_go_through_the_runtime() -> None:
    progress = ProgressReader(STATES)
    request = ChoiceRequest("AgentCore", "Deploy", 180, ())
    chosen = run(agent_runtime.choose_payload("m", request, progress))
    result = RuntimeChooser(client_for(chosen)[0], "m").choose(request, threading.Event(), progress)
    assert result.choice.topic_id == "runtime" and progress.reads == chosen["reads"]

    draft = DraftRequest("AgentCore", "Deploy", ("Basics",), ("Runtime",), 2, None, ())
    drafted = run(agent_runtime.draft_payload("m", draft))
    text = RuntimeDrafter(client_for(drafted)[0], "m").draft(draft, threading.Event())
    assert text.text.title == drafted["text"]["title"]

    with pytest.raises(ExplainerTurnLimitError):
        RuntimeChooser(client_for({"error": "ExplainerTurnLimitError"})[0], "m").choose(
            request, threading.Event(), progress
        )
    with pytest.raises(RuntimeAgentError):
        RuntimeDrafter(client_for({"error": "Boom"})[0], "m").draft(draft, threading.Event())


def test_a_recording_searcher_still_sees_the_passages_retrieved_in_the_runtime() -> None:
    from study_planner_evals.suites import RecordingSearcher

    answer = run(explain_payload())
    recorder = RecordingSearcher(material_service(FakeRetriever([]), ["aws-bedrock-agentcore"]))
    search = CourseSearch(recorder, "aws-bedrock-agentcore")

    RuntimeExplainer(client_for(answer)[0], "m").explain(REQUEST, threading.Event(), search)

    assert recorder.text == {"c1": "Text of c1."}  # the evaluation's judge reads these
