"""Unit tests for tracer setup and span sanitizing (ADR 0003)."""

import pytest
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from study_planner_api.telemetry import (
    SanitizingSpanExporter,
    TelemetryConfigurationError,
    build_tracer_provider,
    install_telemetry,
)


def record(capture_content: bool) -> InMemorySpanExporter:
    """Emit one span full of content and secrets through a sanitizer and return the sink."""
    sink = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(
        SimpleSpanProcessor(SanitizingSpanExporter(sink, capture_content=capture_content))
    )
    with provider.get_tracer("test").start_as_current_span("chat") as span:
        span.set_attribute("gen_ai.request.model", "haiku")
        span.set_attribute("gen_ai.usage.input_tokens", 12)
        span.set_attribute("gen_ai.input.messages", '[{"content": "Pass the exam"}]')
        span.set_attribute("http.request.body", '{"goal": "Pass the exam"}')
        span.set_attribute("gen_ai.tool.call.arguments", '{"explanation": "Why"}')
        span.set_attribute("gen_ai.tool.call.result", '{"status": "ok"}')
        span.set_attribute("http.request.header.authorization", "Bearer abc.def")
        span.set_attribute("note", "key AKIAABCDEFGHIJKLMNOP and sk-lf-1234-abcd")
        span.set_attribute("aws.config", "aws_session_token=FwoGZXIvYXdzEJr")
        span.add_event("gen_ai.user.message", {"content": "Pass the exam"})
        span.add_event("retry", {"attempt": 1})
    return sink


def test_content_is_kept_when_capture_is_on_but_secrets_are_always_redacted() -> None:
    (span,) = record(capture_content=True).get_finished_spans()
    attributes = dict(span.attributes or {})

    assert attributes["gen_ai.input.messages"] == '[{"content": "Pass the exam"}]'
    assert attributes["http.request.body"] == '{"goal": "Pass the exam"}'
    assert attributes["gen_ai.usage.input_tokens"] == 12
    assert attributes["http.request.header.authorization"] == "[REDACTED]"
    assert attributes["note"] == "key [REDACTED] and [REDACTED]"
    assert attributes["aws.config"] == "[REDACTED]"
    assert [event.name for event in span.events] == ["gen_ai.user.message", "retry"]


def test_content_is_removed_when_capture_is_off() -> None:
    (span,) = record(capture_content=False).get_finished_spans()
    attributes = dict(span.attributes or {})

    assert "gen_ai.input.messages" not in attributes
    assert "http.request.body" not in attributes
    assert "gen_ai.tool.call.arguments" not in attributes
    assert "gen_ai.tool.call.result" not in attributes
    assert attributes["gen_ai.request.model"] == "haiku"
    assert attributes["gen_ai.usage.input_tokens"] == 12
    assert [event.name for event in span.events] == ["retry"]


def test_sanitizer_delegates_flush_and_shutdown() -> None:
    sink = InMemorySpanExporter()
    sanitizer = SanitizingSpanExporter(sink, capture_content=True)

    assert sanitizer.force_flush() is True
    sanitizer.shutdown()
    assert sink._stopped  # noqa: SLF001 - the in-memory exporter exposes no public flag


def test_no_endpoint_means_tracing_is_off() -> None:
    assert build_tracer_provider({}) is None


def test_endpoint_builds_a_provider_for_the_api_service() -> None:
    provider = build_tracer_provider(
        {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://collector:4318", "TRACE_CONTENT": "false"}
    )

    assert isinstance(provider, TracerProvider)
    assert provider.resource.attributes["service.name"] == "study-planner-api"
    provider.shutdown()


def test_invalid_trace_content_setting_is_rejected() -> None:
    with pytest.raises(TelemetryConfigurationError, match="TRACE_CONTENT"):
        build_tracer_provider(
            {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://collector:4318", "TRACE_CONTENT": "maybe"}
        )


def test_installing_twice_is_harmless() -> None:
    provider = TracerProvider()
    install_telemetry(provider)
    install_telemetry(provider)


def test_github_tokens_are_redacted_wherever_they_appear() -> None:
    sink = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(SanitizingSpanExporter(sink, True)))
    fine_grained = "github_pat_11ABCDEFG0123456789_abcdefghijklmnopqrstuvwxyz0123456789ABCDEFGH"
    with provider.get_tracer("test").start_as_current_span("tool") as span:
        span.set_attribute("tool.error", f"rejected {fine_grained} today")
        span.set_attribute("tool.other", "classic ghp_0123456789abcdefghijABCDEFGHIJ012345 end")
        span.set_attribute("study_log.body.content", "Done: Runtime. github_pat is a word here.")

    attributes = dict(sink.get_finished_spans()[0].attributes or {})

    assert attributes["tool.error"] == "rejected [REDACTED] today"
    assert attributes["tool.other"] == "classic [REDACTED] end"
    assert attributes["study_log.body.content"] == "Done: Runtime. github_pat is a word here."


def test_google_api_keys_are_redacted_wherever_they_appear() -> None:
    """Slice 5f: the YouTube key lives in AgentCore Identity, but an error text could echo it."""
    sink = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(SanitizingSpanExporter(sink, True)))
    canary = "AIza" + "SyCANARY0123456789abcdefghijklmnopq"
    with provider.get_tracer("test").start_as_current_span("tool") as span:
        span.set_attribute("gateway.error", f"https://www.googleapis.com/x?key={canary}&q=k8s")
        span.set_attribute("resources.query.content", "AIza is just a word")

    attributes = dict(sink.get_finished_spans()[0].attributes or {})

    assert canary not in attributes["gateway.error"]
    assert "[REDACTED]" in attributes["gateway.error"]
    assert attributes["resources.query.content"] == "AIza is just a word"
