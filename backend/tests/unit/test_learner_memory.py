"""Slice 4b: the learner memory port, its adapters and its failure semantics (AC-03 to AC-06)."""

import threading
import time
from datetime import UTC, datetime

import boto3
import pytest
from botocore.exceptions import ClientError
from botocore.stub import Stubber
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.learner_memory import (
    AgentCoreLearnerMemory,
    Forgotten,
    InProcessLearnerMemory,
    LearnerMemoryConfigurationError,
    MemoryEvent,
    forget,
    learner_memory_factory,
    namespace,
    recall,
    remember,
)

LEARNER = "6f1c2b9e-1d2a-4c3b-8e7f-0a1b2c3d4e5f"
OTHER = "0b9f2c1d-3e4a-4b5c-8d6e-7f8091a2b3c4"
PLAN = "11111111-2222-4333-8444-555555555555"
MEMORY_ID = "study_planner-abcdefghij"
R1 = "mem-" + "1" * 36
R2 = "mem-" + "2" * 36
E1 = "1732190400000#a1b2c3"
E2 = "1732190400001#d4e5f6"
NOW = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)


def test_the_namespace_keeps_each_learner_apart() -> None:
    assert namespace(LEARNER) == f"/learners/{LEARNER}/preferences"


def test_in_process_memory_keeps_records_per_learner_newest_first() -> None:
    memory = InProcessLearnerMemory()
    memory.remember(LEARNER, PLAN, MemoryEvent("ASSISTANT", "Suggested Agent Fundamentals"))
    memory.remember(LEARNER, PLAN, MemoryEvent("USER", "Too hard for me right now"))
    memory.remember(LEARNER, PLAN, MemoryEvent("USER", "Good pick"))
    memory.remember(OTHER, PLAN, MemoryEvent("USER", "Not now"))

    assert memory.recall(LEARNER, "anything", 5) == ["Good pick", "Too hard for me right now"]
    assert memory.recall(LEARNER, "anything", 1) == ["Good pick"]
    assert memory.recall(OTHER, "anything", 5) == ["Not now"]


def test_in_process_forget_erases_only_that_learner() -> None:
    memory = InProcessLearnerMemory()
    memory.remember(LEARNER, PLAN, MemoryEvent("ASSISTANT", "Suggested X"))
    memory.remember(LEARNER, "another-plan", MemoryEvent("USER", "Too hard"))
    memory.remember(OTHER, PLAN, MemoryEvent("USER", "Not now"))

    assert memory.forget(LEARNER) == Forgotten(records=1, events=2)
    assert memory.recall(LEARNER, "x", 5) == []
    assert memory.recall(OTHER, "x", 5) == ["Not now"]
    assert memory.forget(LEARNER) == Forgotten(records=0, events=0)


def agentcore() -> tuple[AgentCoreLearnerMemory, Stubber]:
    client = boto3.client(
        "bedrock-agentcore",
        region_name="us-east-2",
        aws_access_key_id="test",
        aws_secret_access_key="test",
    )
    return AgentCoreLearnerMemory(client, MEMORY_ID, now=lambda: NOW), Stubber(client)


def test_agentcore_remember_creates_one_conversational_event() -> None:
    memory, stub = agentcore()
    stub.add_response(
        "create_event",
        {
            "event": {
                "memoryId": MEMORY_ID,
                "actorId": LEARNER,
                "sessionId": PLAN,
                "eventId": E1,
                "eventTimestamp": NOW,
                "branch": {"name": "main"},
                "payload": [],
            }
        },
        {
            "memoryId": MEMORY_ID,
            "actorId": LEARNER,
            "sessionId": PLAN,
            "eventTimestamp": NOW,
            "payload": [{"conversational": {"content": {"text": "Too hard"}, "role": "USER"}}],
        },
    )
    with stub:
        memory.remember(LEARNER, PLAN, MemoryEvent("USER", "Too hard"))
    stub.assert_no_pending_responses()


def test_agentcore_recall_searches_only_the_learners_namespace() -> None:
    memory, stub = agentcore()
    stub.add_response(
        "retrieve_memory_records",
        {
            "memoryRecordSummaries": [
                {
                    "memoryRecordId": R1,
                    "content": {"text": "Prefers short labs"},
                    "memoryStrategyId": "s-1",
                    "namespaces": [namespace(LEARNER)],
                    "createdAt": NOW,
                    "score": 0.9,
                },
            ]
        },
        {
            "memoryId": MEMORY_ID,
            "namespace": namespace(LEARNER),
            "searchCriteria": {"searchQuery": "what next", "topK": 5},
            "maxResults": 5,
        },
    )
    with stub:
        assert memory.recall(LEARNER, "what next", 5) == ["Prefers short labs"]


def test_agentcore_forget_deletes_records_and_every_session_event() -> None:
    memory, stub = agentcore()
    record = {
        "memoryStrategyId": "s-1",
        "namespaces": [namespace(LEARNER)],
        "createdAt": NOW,
        "content": {"text": "x"},
    }
    stub.add_response(
        "list_memory_records",
        {"memoryRecordSummaries": [{**record, "memoryRecordId": R1}], "nextToken": "t"},
        {"memoryId": MEMORY_ID, "namespace": namespace(LEARNER), "maxResults": 100},
    )
    stub.add_response(
        "list_memory_records",
        {"memoryRecordSummaries": [{**record, "memoryRecordId": R2}]},
        {
            "memoryId": MEMORY_ID,
            "namespace": namespace(LEARNER),
            "maxResults": 100,
            "nextToken": "t",
        },
    )
    stub.add_response(
        "batch_delete_memory_records",
        {
            "successfulRecords": [
                {"memoryRecordId": R1, "status": "SUCCEEDED"},
                {"memoryRecordId": R2, "status": "SUCCEEDED"},
            ],
            "failedRecords": [],
        },
        {"memoryId": MEMORY_ID, "records": [{"memoryRecordId": R1}, {"memoryRecordId": R2}]},
    )
    stub.add_response(
        "list_sessions",
        {"sessionSummaries": [{"sessionId": PLAN, "actorId": LEARNER, "createdAt": NOW}]},
        {"memoryId": MEMORY_ID, "actorId": LEARNER, "maxResults": 100},
    )
    event = {
        "memoryId": MEMORY_ID,
        "actorId": LEARNER,
        "sessionId": PLAN,
        "eventTimestamp": NOW,
        "payload": [],
        "branch": {"name": "main"},
    }
    stub.add_response(
        "list_events",
        {"events": [{**event, "eventId": E1}, {**event, "eventId": E2}]},
        {
            "memoryId": MEMORY_ID,
            "sessionId": PLAN,
            "actorId": LEARNER,
            "includePayloads": False,
            "maxResults": 100,
        },
    )
    for event_id in (E1, E2):
        stub.add_response(
            "delete_event",
            {"eventId": event_id},
            {"memoryId": MEMORY_ID, "sessionId": PLAN, "actorId": LEARNER, "eventId": event_id},
        )
    with stub:
        assert memory.forget(LEARNER) == Forgotten(records=2, events=2)
    stub.assert_no_pending_responses()


def test_agentcore_forget_with_nothing_stored_makes_no_deletes() -> None:
    memory, stub = agentcore()
    stub.add_response("list_memory_records", {"memoryRecordSummaries": []}, None)
    stub.add_response("list_sessions", {"sessionSummaries": []}, None)
    with stub:
        assert memory.forget(LEARNER) == Forgotten(records=0, events=0)


def test_agentcore_forget_fails_when_a_record_is_not_deleted() -> None:
    memory, stub = agentcore()
    stub.add_response(
        "list_memory_records",
        {
            "memoryRecordSummaries": [
                {
                    "memoryRecordId": R1,
                    "memoryStrategyId": "s-1",
                    "namespaces": [],
                    "createdAt": NOW,
                    "content": {"text": "x"},
                }
            ]
        },
        None,
    )
    stub.add_response(
        "batch_delete_memory_records",
        {"successfulRecords": [], "failedRecords": [{"memoryRecordId": R1, "status": "FAILED"}]},
        None,
    )
    with stub, pytest.raises(RuntimeError, match="1 memory record"):
        memory.forget(LEARNER)


class BrokenMemory:
    def recall(self, learner_id: str, query: str, limit: int) -> list[str]:
        raise ClientError({"Error": {"Code": "ThrottlingException"}}, "RetrieveMemoryRecords")

    def remember(self, learner_id: str, plan_id: str, event: MemoryEvent) -> None:
        raise ClientError({"Error": {"Code": "ThrottlingException"}}, "CreateEvent")

    def forget(self, learner_id: str) -> Forgotten:
        raise ClientError({"Error": {"Code": "ThrottlingException"}}, "ListSessions")


class SlowMemory(InProcessLearnerMemory):
    def __init__(self) -> None:
        super().__init__()
        self.release = threading.Event()

    def recall(self, learner_id: str, query: str, limit: int) -> list[str]:
        self.release.wait(5)
        return ["too late"]


def finished(spans: InMemorySpanExporter, name: str):  # type: ignore[no-untyped-def]
    return next(span for span in spans.get_finished_spans() if span.name == name)


def test_recall_is_traced_with_its_records(spans: InMemorySpanExporter) -> None:
    memory = InProcessLearnerMemory()
    memory.remember(LEARNER, PLAN, MemoryEvent("USER", "Prefers labs"))

    assert recall(memory, LEARNER, "what next") == (["Prefers labs"], "ok")

    span = finished(spans, "memory.recall")
    assert span.attributes is not None
    assert span.attributes["memory.status"] == "ok"
    assert span.attributes["memory.records_returned"] == 1
    assert span.attributes["memory.recalled.content"] == ("Prefers labs",)


def test_a_failed_recall_means_no_memory(spans: InMemorySpanExporter) -> None:
    assert recall(BrokenMemory(), LEARNER, "what next") == ([], "unavailable")
    span = finished(spans, "memory.recall")
    assert span.attributes is not None
    assert span.attributes["memory.status"] == "unavailable"
    assert span.attributes["memory.error_type"] == "ClientError"


def test_a_slow_recall_is_abandoned_after_the_timeout(spans: InMemorySpanExporter) -> None:
    memory = SlowMemory()
    started = time.perf_counter()

    assert recall(memory, LEARNER, "what next", timeout_seconds=0.05) == ([], "timeout")

    assert time.perf_counter() - started < 1
    memory.release.set()


def test_remember_is_traced_and_reports_failure(spans: InMemorySpanExporter) -> None:
    memory = InProcessLearnerMemory()
    assert remember(memory, LEARNER, PLAN, MemoryEvent("USER", "Too hard")) == "ok"
    span = finished(spans, "memory.remember")
    assert span.attributes is not None
    assert span.attributes["memory.role"] == "USER"
    assert span.attributes["memory.content"] == "Too hard"

    spans.clear()
    assert remember(BrokenMemory(), LEARNER, PLAN, MemoryEvent("USER", "x")) == "unavailable"
    assert finished(spans, "memory.remember").attributes["memory.status"] == "unavailable"  # type: ignore[index]


def test_forget_is_traced_and_raises_on_failure(spans: InMemorySpanExporter) -> None:
    memory = InProcessLearnerMemory()
    memory.remember(LEARNER, PLAN, MemoryEvent("USER", "x"))
    assert forget(memory, LEARNER) == Forgotten(records=1, events=1)
    span = finished(spans, "memory.forget")
    assert span.attributes is not None
    assert span.attributes["memory.records_deleted"] == 1
    assert span.attributes["memory.events_deleted"] == 1

    with pytest.raises(ClientError):
        forget(BrokenMemory(), LEARNER)


def test_the_factory_defaults_to_one_in_process_memory() -> None:
    make = learner_memory_factory({})
    assert isinstance(make(), InProcessLearnerMemory)


def test_the_factory_builds_the_agentcore_adapter() -> None:
    make = learner_memory_factory(
        {
            "LEARNER_MEMORY_BACKEND": "agentcore",
            "AGENTCORE_MEMORY_ID": MEMORY_ID,
            "AWS_ACCESS_KEY_ID": "test",
            "AWS_SECRET_ACCESS_KEY": "test",
        }
    )
    memory = make()
    assert isinstance(memory, AgentCoreLearnerMemory)
    assert memory.memory_id == MEMORY_ID


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({"LEARNER_MEMORY_BACKEND": "agentcore"}, "AGENTCORE_MEMORY_ID"),
        ({"LEARNER_MEMORY_BACKEND": "redis"}, "local or agentcore"),
    ],
)
def test_the_factory_rejects_bad_settings(env: dict[str, str], message: str) -> None:
    with pytest.raises(LearnerMemoryConfigurationError, match=message):
        learner_memory_factory(env)
