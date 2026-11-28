"""Shared test doubles and fixtures."""

import os
import tempfile
from collections.abc import Iterator

# Tests are hermetic: a shell that exports tracing or provider settings must not change them.
for _name in (
    "OTEL_EXPORTER_OTLP_ENDPOINT",
    "TRACE_CONTENT",
    "MODEL_PROVIDER",
    "DATA_BACKEND",
    "COURSE_MATERIAL_BACKEND",
    "ADMIN_TOKEN",
    "LEARNER_MEMORY_BACKEND",
    "TOOLS_BACKEND",
    "GATEWAY_URL",
    "GUARDRAIL_MODE",
    "GUARDRAIL_ID",
    "GUARDRAIL_VERSION",
):
    os.environ.pop(_name, None)
# Local course material defaults to a fresh empty folder, never the developer's own material.
os.environ["COURSE_MATERIAL_DIR"] = tempfile.mkdtemp(prefix="study-planner-material-")

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.learner_memory import InProcessLearnerMemory
from study_planner_api.main import create_app
from study_planner_api.telemetry import SanitizingSpanExporter, install_telemetry
from tests.doubles import LEARNER_HEADERS, FakePlanRepository, material_service

# One global tracer provider per test session (OpenTelemetry allows setting it only once).
# Spans pass through the same sanitizing exporter as production, into memory.
TEST_EXPORTER = InMemorySpanExporter()
TEST_SANITIZER = SanitizingSpanExporter(TEST_EXPORTER, capture_content=True)
TEST_PROVIDER = TracerProvider()
TEST_PROVIDER.add_span_processor(SimpleSpanProcessor(TEST_SANITIZER))
install_telemetry(TEST_PROVIDER)


@pytest.fixture
def repository() -> FakePlanRepository:
    """Return a fresh repository for every test."""
    return FakePlanRepository()


@pytest.fixture
def memory() -> InProcessLearnerMemory:
    """Return a fresh in-process learner memory for every test."""
    return InProcessLearnerMemory()


@pytest.fixture
def client(repository: FakePlanRepository, memory: InProcessLearnerMemory) -> Iterator[TestClient]:
    """Return a test client with isolated persistence, memory and in-memory tracing."""
    app = create_app(
        repository,
        tracer_provider=TEST_PROVIDER,
        course_material=material_service(),
        learner_memory=memory,
    )
    with TestClient(app, headers=LEARNER_HEADERS) as test_client:
        yield test_client


@pytest.fixture
def tracer_provider() -> TracerProvider:
    """The session's test tracer provider (never import conftest as a module: it would copy it)."""
    return TEST_PROVIDER


@pytest.fixture
def spans() -> Iterator[InMemorySpanExporter]:
    """Return the in-memory span exporter, emptied, with content capture on."""
    TEST_EXPORTER.clear()
    TEST_SANITIZER.capture_content = True
    yield TEST_EXPORTER
    TEST_SANITIZER.capture_content = True


@pytest.fixture
def content_off(spans: InMemorySpanExporter) -> InMemorySpanExporter:
    """Turn trace content capture off for one test, as TRACE_CONTENT=false does."""
    TEST_SANITIZER.capture_content = False
    return spans
