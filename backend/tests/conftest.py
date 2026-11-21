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
):
    os.environ.pop(_name, None)
# Local course material defaults to a fresh empty folder, never the developer's own material.
os.environ["COURSE_MATERIAL_DIR"] = tempfile.mkdtemp(prefix="study-planner-material-")

import pytest
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.domain import StudyPlan
from study_planner_api.main import create_app
from study_planner_api.repository import PlanAlreadyExistsError
from study_planner_api.telemetry import SanitizingSpanExporter, install_telemetry
from tests.doubles import material_service

# One global tracer provider per test session (OpenTelemetry allows setting it only once).
# Spans pass through the same sanitizing exporter as production, into memory.
TEST_EXPORTER = InMemorySpanExporter()
TEST_SANITIZER = SanitizingSpanExporter(TEST_EXPORTER, capture_content=True)
TEST_PROVIDER = TracerProvider()
TEST_PROVIDER.add_span_processor(SimpleSpanProcessor(TEST_SANITIZER))
install_telemetry(TEST_PROVIDER)


class FakePlanRepository:
    """Small test repository that implements the production repository contract."""

    def __init__(self) -> None:
        self.plans: dict[str, StudyPlan] = {}

    def create(self, plan: StudyPlan) -> None:
        if plan.plan_id in self.plans:
            raise PlanAlreadyExistsError(plan.plan_id)
        self.plans[plan.plan_id] = plan

    def get(self, plan_id: str) -> StudyPlan | None:
        return self.plans.get(plan_id)


@pytest.fixture
def repository() -> FakePlanRepository:
    """Return a fresh repository for every test."""
    return FakePlanRepository()


@pytest.fixture
def client(repository: FakePlanRepository) -> Iterator[TestClient]:
    """Return a test client with isolated persistence and in-memory tracing."""
    app = create_app(repository, tracer_provider=TEST_PROVIDER, course_material=material_service())
    with TestClient(app) as test_client:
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
