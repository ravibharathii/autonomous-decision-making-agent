"""The Strands agents on AgentCore Runtime (Slice 7, D1).

The API sends the same requests it builds today and gets the same results back, so its checks,
citation validation and labelled fallbacks do not change. The Runtime side (`dispatch`) rebuilds
each agent's tools from plain data: a course search bound to the subject, the What's New lookup,
or the plan's progress snapshot. It answers with what the API needs to check the answer: the
passages retrieved, the updates returned, and the progress reads. Agent errors travel by name and
are raised again on the API side as the same exceptions.
"""

import hashlib
import json
import threading
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from contextvars import ContextVar, copy_context
from dataclasses import asdict
from typing import Any
from uuid import uuid4

from opentelemetry import trace

from study_planner_api.course_material import RetrievedChunk
from study_planner_api.domain import AwsUpdate
from study_planner_api.explainer import (
    CourseSearch,
    ExplainerOutputError,
    ExplainerOutputLimitError,
    ExplainerResult,
    ExplainerTurnLimitError,
    ExplanationRequest,
    PlanExplanation,
    RetrievalError,
    Searcher,
    ToolGateway,
    UpdatesLookup,
)
from study_planner_api.next_activity import (
    ActivityChoice,
    ChoiceRequest,
    ChooserResult,
    ProgressReader,
    TopicState,
)
from study_planner_api.study_log import DrafterResult, DraftRequest, StudyLogText

DEFAULT_TIMEOUT_SECONDS = 90.0
# One session per learner: their requests share a warm microVM, and learners never share one.
SESSION: ContextVar[str | None] = ContextVar("agent_runtime_session", default=None)
KNOWN_ERRORS: Mapping[str, type[Exception]] = {
    error.__name__: error
    for error in (
        ExplainerOutputError,
        ExplainerOutputLimitError,
        ExplainerTurnLimitError,
        RetrievalError,
    )
}


class RuntimeAgentError(RuntimeError):
    """The Runtime answered with an error the API has no own type for: a model error."""


def learner_session(learner_id: str) -> str:
    """A Runtime session ID for one learner: stable, at least 33 characters, not the raw ID."""
    return "learner-" + hashlib.sha256(learner_id.encode()).hexdigest()[:40]


def session_id() -> str:
    return SESSION.get() or f"anonymous-{uuid4().hex}"


# --- the wire format ------------------------------------------------------------------------


def explain_payload(
    model_id: str,
    request: ExplanationRequest,
    search: CourseSearch | None,
    updates: UpdatesLookup | None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    return {
        "agent": "explain",
        "model_id": model_id,
        "request": asdict(request),
        "subject_id": search.subject_id if search is not None else None,
        "updates": updates is not None,
        "timeout_seconds": timeout_seconds,
    }


def choose_payload(
    model_id: str,
    request: ChoiceRequest,
    progress: ProgressReader,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    return {
        "agent": "choose",
        "model_id": model_id,
        "request": asdict(request),
        "states": [asdict(state) for state in progress.states],
        "timeout_seconds": timeout_seconds,
    }


def draft_payload(
    model_id: str, request: DraftRequest, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
) -> dict[str, Any]:
    return {
        "agent": "draft",
        "model_id": model_id,
        "request": asdict(request),
        "timeout_seconds": timeout_seconds,
    }


def _tuples(data: dict[str, Any]) -> dict[str, Any]:
    return {key: tuple(value) if isinstance(value, list) else value for key, value in data.items()}


# --- the Runtime side -----------------------------------------------------------------------


def _bounded(work: Callable[[threading.Event], Any], timeout_seconds: float) -> Any:
    """Run an agent with the API's own time limit, cancelling it when the limit passes."""
    cancel = threading.Event()
    executor = ThreadPoolExecutor(max_workers=1)
    try:
        return executor.submit(copy_context().run, work, cancel).result(timeout_seconds)
    except FutureTimeoutError:
        cancel.set()
        raise TimeoutError("the agent ran out of time") from None
    finally:
        executor.shutdown(wait=False)


def _explain(
    payload: dict[str, Any],
    agents: Any,
    material: Callable[[], Searcher],
    tools: Callable[[], ToolGateway],
) -> dict[str, Any]:
    request = ExplanationRequest(**_tuples(payload["request"]))
    subject = payload["subject_id"]
    search = CourseSearch(material(), subject) if subject else None
    updates = UpdatesLookup(tools()) if payload["updates"] and search is not None else None
    answer: dict[str, Any] = {}
    try:

        def work(cancel: threading.Event) -> ExplainerResult:
            if updates is None:
                result: ExplainerResult = agents.explainer.explain(request, cancel, search)
            else:
                result = agents.explainer.explain(request, cancel, search, updates)
            return result

        result = _bounded(work, payload.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS))
        answer = {
            "explanation": result.explanation.model_dump(),
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
            "model_turns": result.model_turns,
        }
    except Exception as error:
        answer = {"error": type(error).__name__}
    return answer | {
        "searches": search.searches if search else 0,
        "search_failed": search.failed if search else False,
        "retrieved": [asdict(c) for c in search.retrieved.values()] if search else [],
        "lookups": updates.lookups if updates else 0,
        "updates_failed": updates.failed if updates else False,
        "updates": [asdict(u) for u in updates.returned.values()] if updates else [],
    }


def _choose(payload: dict[str, Any], agents: Any) -> dict[str, Any]:
    request = ChoiceRequest(**_tuples(payload["request"]))
    progress = ProgressReader(tuple(TopicState(**_tuples(s)) for s in payload["states"]))
    result: ChooserResult = _bounded(
        lambda cancel: agents.chooser.choose(request, cancel, progress),
        payload.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS),
    )
    return {
        "choice": result.choice.model_dump(),
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "model_turns": result.model_turns,
        "reads": progress.reads,
    }


def _draft(payload: dict[str, Any], agents: Any) -> dict[str, Any]:
    request = DraftRequest(**_tuples(payload["request"]))
    result: DrafterResult = _bounded(
        lambda cancel: agents.drafter.draft(request, cancel),
        payload.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS),
    )
    return {
        "text": result.text.model_dump(),
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
    }


def dispatch(
    payload: dict[str, Any],
    agents_for: Callable[[str], Any],
    material: Callable[[], Searcher],
    tools: Callable[[], ToolGateway],
) -> dict[str, Any]:
    """One invocation in the Runtime: never raises; an error is an answer with its name."""
    try:
        agent = payload["agent"]
        agents = agents_for(payload["model_id"])
        if agent == "explain":
            return _explain(payload, agents, material, tools)
        if agent == "choose":
            return _choose(payload, agents)
        if agent == "draft":
            return _draft(payload, agents)
        return {"error": "UnknownAgent"}
    except Exception as error:
        return {"error": type(error).__name__}


# --- the API side ---------------------------------------------------------------------------


def _traceparent() -> str | None:
    context = trace.get_current_span().get_span_context()
    if not context.is_valid:
        return None
    return f"00-{context.trace_id:032x}-{context.span_id:016x}-{context.trace_flags:02x}"


class RuntimeClient:
    """`InvokeAgentRuntime` on one runtime, in the learner's session, continuing the trace."""

    def __init__(self, client: Callable[[], Any], runtime_arn: str) -> None:
        self._client = client
        self.runtime_arn = runtime_arn

    def invoke(self, payload: dict[str, Any]) -> dict[str, Any]:
        parent = _traceparent()
        if parent:
            payload = {**payload, "traceparent": parent}  # the Runtime continues this trace
        request: dict[str, Any] = {
            "agentRuntimeArn": self.runtime_arn,
            "runtimeSessionId": session_id(),
            "payload": json.dumps(payload).encode(),
            "contentType": "application/json",
            "accept": "application/json",
        }
        if parent:
            request["traceParent"] = parent
        response = self._client().invoke_agent_runtime(**request)
        answer: dict[str, Any] = json.loads(response["response"].read())
        return answer


def _raise(answer: dict[str, Any]) -> None:
    name = answer.get("error")
    if name:
        raise KNOWN_ERRORS.get(name, RuntimeAgentError)(name)


class _RuntimeAgent:
    provider = "bedrock"

    def __init__(self, client: RuntimeClient, model_id: str) -> None:
        self._client = client
        self.model_id = model_id


class RuntimeExplainer(_RuntimeAgent):
    """The explainer, run in the Runtime; the API's search and lookup are filled from the answer."""

    def explain(
        self,
        request: ExplanationRequest,
        cancel: threading.Event,
        search: CourseSearch | None,
        updates: UpdatesLookup | None = None,
    ) -> ExplainerResult:
        answer = self._client.invoke(explain_payload(self.model_id, request, search, updates))
        if search is not None:
            search.searches = answer.get("searches", 0)
            search.failed = answer.get("search_failed", False)
            search.absorb([RetrievedChunk(**item) for item in answer.get("retrieved", [])])
        if updates is not None:
            updates.lookups = answer.get("lookups", 0)
            updates.failed = answer.get("updates_failed", False)
            for item in answer.get("updates", []):
                updates.returned[item["update_id"]] = AwsUpdate(**item)
        _raise(answer)
        return ExplainerResult(
            PlanExplanation.model_validate(answer["explanation"]),
            answer.get("input_tokens"),
            answer.get("output_tokens"),
            answer.get("model_turns"),
        )


class RuntimeChooser(_RuntimeAgent):
    def choose(
        self, request: ChoiceRequest, cancel: threading.Event, progress: ProgressReader
    ) -> ChooserResult:
        answer = self._client.invoke(choose_payload(self.model_id, request, progress))
        _raise(answer)
        progress.reads = answer.get("reads", 0)
        return ChooserResult(
            ActivityChoice.model_validate(answer["choice"]),
            answer.get("input_tokens"),
            answer.get("output_tokens"),
            answer.get("model_turns"),
        )


class RuntimeDrafter(_RuntimeAgent):
    def draft(self, request: DraftRequest, cancel: threading.Event) -> DrafterResult:
        answer = self._client.invoke(draft_payload(self.model_id, request))
        _raise(answer)
        return DrafterResult(
            StudyLogText.model_validate(answer["text"]),
            answer.get("input_tokens"),
            answer.get("output_tokens"),
        )
