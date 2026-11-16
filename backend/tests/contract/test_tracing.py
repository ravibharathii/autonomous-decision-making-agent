"""Contract tests: one trace per plan request, with content controls (AC-05, AC-06, AC-07)."""

import time

from fastapi import Response
from fastapi.testclient import TestClient
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.domain import StudyPlan
from study_planner_api.main import PlanResponse, _traced, create_app
from study_planner_api.telemetry import build_tracer_provider


class MemoryRepository:
    def __init__(self) -> None:
        self.plans: dict[str, StudyPlan] = {}

    def create(self, plan: StudyPlan) -> None:
        self.plans[plan.plan_id] = plan

    def get(self, plan_id: str) -> StudyPlan | None:
        return self.plans.get(plan_id)

REQUEST = {
    "subject_id": "aws-bedrock-agentcore",
    "goal": "Ship a traced agent",
    "weekly_minutes": 300,
    "target_weeks": 8,
}


def by_name(spans: tuple[ReadableSpan, ...]) -> dict[str, ReadableSpan]:
    return {span.name: span for span in spans}


def test_a_plan_request_produces_one_connected_trace(
    client: TestClient, spans: InMemorySpanExporter
) -> None:
    response = client.post("/plans", json=REQUEST)

    finished = spans.get_finished_spans()
    named = by_name(finished)
    root = named["POST /plans"]
    assert {span.context.trace_id for span in finished} == {root.context.trace_id}
    assert response.headers["X-Trace-Id"] == format(root.context.trace_id, "032x")
    root_attributes = dict(root.attributes or {})
    assert root_attributes["correlation_id"] == response.headers["X-Correlation-ID"]
    assert "Ship a traced agent" in str(root_attributes["http.request.body"])
    assert response.json()["plan_id"] in str(root_attributes["http.response.body"])

    planner = named["planner.create_plan"]
    explain = named["plan.explain"]
    validate = named["plan.validate"]
    for child in (planner, explain):
        assert child.parent is not None and child.parent.span_id == root.context.span_id
    assert validate.parent is not None and validate.parent.span_id == explain.context.span_id
    assert dict(explain.attributes or {}) == {
        "gen_ai.provider.name": "fake",
        "gen_ai.request.model": "fake-explainer-v1",
        "prompt.version": "plan_explainer_v2",
    }
    assert dict(validate.attributes or {})["plan.source"] == "agent"
    assert "plan.fallback_reason" not in dict(validate.attributes or {})


def test_the_explainer_runs_inside_the_request_trace(
    client: TestClient, spans: InMemorySpanExporter
) -> None:
    """The worker thread that calls the model keeps the request's trace context."""
    client.post("/plans", json=REQUEST)

    named = by_name(spans.get_finished_spans())
    worker = named["explainer.call"]
    assert worker.context.trace_id == named["POST /plans"].context.trace_id
    assert worker.parent is not None
    assert worker.parent.span_id == named["plan.explain"].context.span_id


def test_a_fallback_is_recorded_on_the_validation_span(
    client: TestClient, spans: InMemorySpanExporter
) -> None:
    client.post("/plans", json={**REQUEST, "goal": "Learn #fail-agent"})

    attributes = dict(by_name(spans.get_finished_spans())["plan.validate"].attributes or {})
    assert attributes["plan.source"] == "baseline"
    assert attributes["plan.fallback_reason"] == "model_error"


def test_content_capture_off_removes_bodies(
    client: TestClient, content_off: InMemorySpanExporter
) -> None:
    client.post("/plans", json=REQUEST)

    for span in content_off.get_finished_spans():
        attributes = dict(span.attributes or {})
        assert "http.request.body" not in attributes
        assert "http.response.body" not in attributes
        assert all("Ship a traced agent" not in str(value) for value in attributes.values())


def test_retrieving_a_plan_is_traced_with_its_response_body(
    client: TestClient, spans: InMemorySpanExporter
) -> None:
    plan_id = client.post("/plans", json=REQUEST).json()["plan_id"]
    spans.clear()

    client.get(f"/plans/{plan_id}")

    (root,) = [span for span in spans.get_finished_spans() if span.name == "GET /plans/{plan_id}"]
    assert plan_id in str(dict(root.attributes or {})["http.response.body"])


def test_an_unreachable_collector_never_blocks_plan_creation() -> None:
    provider = build_tracer_provider({"OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:9"})
    assert provider is not None
    with TestClient(create_app(MemoryRepository(), tracer_provider=provider)) as client:
        started = time.perf_counter()
        response = client.post("/plans", json=REQUEST)
        elapsed = time.perf_counter() - started

    assert response.status_code == 201
    assert elapsed < 1.0


def test_no_trace_header_is_added_when_no_trace_is_active() -> None:
    """With tracing off there is no active span, so the response carries no trace ID."""
    body = PlanResponse(
        plan_id="p",
        correlation_id="c",
        version=1,
        status="active",
        subject_id="s",
        goal="g",
        weekly_minutes=1,
        target_weeks=1,
        activities=[],
        generation=None,
    )
    response = Response()

    assert _traced(body, response) is body
    assert "X-Trace-Id" not in response.headers


def test_pending_spans_are_flushed_when_the_app_shuts_down() -> None:
    """Stopping the API (Ctrl+C, deploy, test teardown) must not drop the last traces."""
    provider = build_tracer_provider({"OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:9"})
    assert provider is not None
    flushed: list[bool] = []
    provider.force_flush = lambda timeout_millis=30000: flushed.append(True) or True  # type: ignore[method-assign]

    with TestClient(create_app(MemoryRepository(), tracer_provider=provider)):
        assert flushed == []

    assert flushed == [True]
