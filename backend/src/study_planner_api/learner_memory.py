"""What the agent remembers about a learner between sessions (Slice 4b, AgentCore Memory).

Short-term memory: one conversational event per suggestion (ASSISTANT) and per reaction (USER),
with actor = learner ID and session = plan ID. Long-term memory: AgentCore's built-in
USER_PREFERENCE strategy extracts preference records from those events in the background, into
the learner's own namespace. DynamoDB stays the system of record for progress.

Failure semantics: recall and remember never break a suggestion (they report a status instead);
forget raises, because telling a learner their data is gone when it is not would be wrong.

LEARNER_MEMORY_BACKEND=local (default): in-process, lost on restart, $0.
LEARNER_MEMORY_BACKEND=agentcore: AGENTCORE_MEMORY_ID in AGENTCORE_REGION (default us-east-2).
"""

import contextvars
import logging
from collections.abc import Callable, Iterator, Mapping
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal, Protocol

import boto3
from botocore.config import Config
from opentelemetry import trace

NAMESPACE_TEMPLATE = "/learners/{actorId}/preferences"  # must match the Terraform strategy
RECALL_LIMIT = 5
RECALL_TIMEOUT_SECONDS = 2.0
NOTE_MAX_LENGTH = 280
_PAGE = 100  # the most AgentCore lists or deletes per call

logger = logging.getLogger("study_planner_api")
tracer = trace.get_tracer("study_planner_api")


class LearnerMemoryConfigurationError(ValueError):
    """Raised at startup when the learner memory settings are invalid."""


@dataclass(frozen=True)
class MemoryEvent:
    """One short-term event: who said it and what was said."""

    role: Literal["USER", "ASSISTANT"]
    text: str


@dataclass(frozen=True)
class Forgotten:
    """How much was erased for a learner."""

    records: int
    events: int


class LearnerMemory(Protocol):
    """The memory port. Every call is scoped to one learner (the AgentCore actor)."""

    def recall(self, learner_id: str, query: str, limit: int) -> list[str]:
        """Return up to limit long-term records about this learner, most relevant first."""
        ...

    def remember(self, learner_id: str, plan_id: str, event: MemoryEvent) -> None:
        """Store one short-term event in the learner's session for this plan."""
        ...

    def forget(self, learner_id: str) -> Forgotten:
        """Delete every long-term record and short-term event of this learner."""
        ...


def namespace(learner_id: str) -> str:
    """The learner's own long-term namespace."""
    return NAMESPACE_TEMPLATE.replace("{actorId}", learner_id)


class InProcessLearnerMemory:
    """A cost-free stand-in for --fake and --local. Each USER event becomes a record at once,
    where AgentCore would extract preferences from the conversation in the background."""

    def __init__(self) -> None:
        self._events: dict[str, dict[str, list[MemoryEvent]]] = {}
        self._records: dict[str, list[str]] = {}

    def recall(self, learner_id: str, query: str, limit: int) -> list[str]:
        return list(reversed(self._records.get(learner_id, [])))[:limit]

    def remember(self, learner_id: str, plan_id: str, event: MemoryEvent) -> None:
        self._events.setdefault(learner_id, {}).setdefault(plan_id, []).append(event)
        if event.role == "USER":
            self._records.setdefault(learner_id, []).append(event.text)

    def forget(self, learner_id: str) -> Forgotten:
        sessions = self._events.pop(learner_id, {})
        records = self._records.pop(learner_id, [])
        return Forgotten(len(records), sum(len(events) for events in sessions.values()))


def _pages(call: Callable[..., Any], key: str, **arguments: Any) -> Iterator[dict[str, Any]]:
    token: str | None = None
    while True:
        response = call(**arguments, maxResults=_PAGE, **({"nextToken": token} if token else {}))
        yield from response.get(key, [])
        token = response.get("nextToken")
        if not token:
            return


class AgentCoreLearnerMemory:
    """AgentCore Memory through its data-plane API (boto3 `bedrock-agentcore`)."""

    def __init__(
        self, client: Any, memory_id: str, now: Callable[[], datetime] | None = None
    ) -> None:
        self._client = client
        self.memory_id = memory_id
        self._now = now or (lambda: datetime.now(UTC))

    def recall(self, learner_id: str, query: str, limit: int) -> list[str]:
        response = self._client.retrieve_memory_records(
            memoryId=self.memory_id,
            namespace=namespace(learner_id),
            searchCriteria={"searchQuery": query, "topK": limit},
            maxResults=limit,
        )
        return [item["content"]["text"] for item in response.get("memoryRecordSummaries", [])]

    def remember(self, learner_id: str, plan_id: str, event: MemoryEvent) -> None:
        self._client.create_event(
            memoryId=self.memory_id,
            actorId=learner_id,
            sessionId=plan_id,
            eventTimestamp=self._now(),
            payload=[{"conversational": {"content": {"text": event.text}, "role": event.role}}],
        )

    def forget(self, learner_id: str) -> Forgotten:
        record_ids = [
            item["memoryRecordId"]
            for item in _pages(
                self._client.list_memory_records,
                "memoryRecordSummaries",
                memoryId=self.memory_id,
                namespace=namespace(learner_id),
            )
        ]
        failed = 0
        for start in range(0, len(record_ids), _PAGE):
            batch = record_ids[start : start + _PAGE]
            response = self._client.batch_delete_memory_records(
                memoryId=self.memory_id, records=[{"memoryRecordId": rid} for rid in batch]
            )
            failed += len(response.get("failedRecords", []))
        if failed:
            raise RuntimeError(f"{failed} memory record(s) could not be deleted")
        events = 0
        sessions = list(
            _pages(
                self._client.list_sessions,
                "sessionSummaries",
                memoryId=self.memory_id,
                actorId=learner_id,
            )
        )
        for session in sessions:
            for event in list(
                _pages(
                    self._client.list_events,
                    "events",
                    memoryId=self.memory_id,
                    sessionId=session["sessionId"],
                    actorId=learner_id,
                    includePayloads=False,
                )
            ):
                self._client.delete_event(
                    memoryId=self.memory_id,
                    sessionId=session["sessionId"],
                    actorId=learner_id,
                    eventId=event["eventId"],
                )
                events += 1
        return Forgotten(len(record_ids), events)


def recall(
    memory: LearnerMemory,
    learner_id: str,
    query: str,
    timeout_seconds: float = RECALL_TIMEOUT_SECONDS,
) -> tuple[list[str], str]:
    """Recall within the time limit; on failure or timeout carry on without memory."""
    with tracer.start_as_current_span("memory.recall") as span:
        span.set_attribute("memory.limit", RECALL_LIMIT)
        executor = ThreadPoolExecutor(max_workers=1)
        context = contextvars.copy_context()
        try:
            future = executor.submit(context.run, memory.recall, learner_id, query, RECALL_LIMIT)
            records, status = future.result(timeout_seconds), "ok"
        except FutureTimeoutError:
            records, status = [], "timeout"
        except Exception as error:
            records, status = [], "unavailable"
            span.set_attribute("memory.error_type", type(error).__name__)
            logger.warning(
                "memory_unavailable operation=recall error_type=%s", type(error).__name__
            )
        finally:
            executor.shutdown(wait=False)
        span.set_attribute("memory.status", status)
        span.set_attribute("memory.records_returned", len(records))
        span.set_attribute("memory.recalled.content", records)
        return records, status


def remember(memory: LearnerMemory, learner_id: str, plan_id: str, event: MemoryEvent) -> str:
    """Store one event; a failure is recorded, never raised."""
    with tracer.start_as_current_span("memory.remember") as span:
        span.set_attribute("memory.role", event.role)
        span.set_attribute("memory.content", event.text)
        try:
            memory.remember(learner_id, plan_id, event)
            status = "ok"
        except Exception as error:
            status = "unavailable"
            span.set_attribute("memory.error_type", type(error).__name__)
            logger.warning(
                "memory_unavailable operation=remember error_type=%s", type(error).__name__
            )
        span.set_attribute("memory.status", status)
        return status


def forget(memory: LearnerMemory, learner_id: str) -> Forgotten:
    """Erase the learner's memory; raises if that could not be done."""
    with tracer.start_as_current_span("memory.forget") as span:
        forgotten = memory.forget(learner_id)
        span.set_attribute("memory.records_deleted", forgotten.records)
        span.set_attribute("memory.events_deleted", forgotten.events)
        return forgotten


def learner_memory_factory(env: Mapping[str, str]) -> Callable[[], LearnerMemory]:
    """Validate settings now; return a function that connects on first use."""
    backend = env.get("LEARNER_MEMORY_BACKEND", "local").strip()
    if backend == "local":
        return InProcessLearnerMemory
    if backend == "agentcore":
        memory_id = env.get("AGENTCORE_MEMORY_ID", "").strip()
        if not memory_id:
            raise LearnerMemoryConfigurationError(
                "LEARNER_MEMORY_BACKEND=agentcore needs AGENTCORE_MEMORY_ID"
            )
        region = env.get("AGENTCORE_REGION", "us-east-2")

        def agentcore() -> LearnerMemory:
            config = Config(connect_timeout=2, read_timeout=5, retries={"max_attempts": 2})
            client = boto3.client("bedrock-agentcore", region_name=region, config=config)
            return AgentCoreLearnerMemory(client, memory_id)

        return agentcore
    raise LearnerMemoryConfigurationError(
        f"LEARNER_MEMORY_BACKEND must be local or agentcore; got '{backend}'"
    )
