"""OpenTelemetry setup: one tracer provider, content controls and secret redaction (ADR 0003)."""

import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import boto3
import requests
from botocore.auth import SigV4Auth
from botocore.awsrequest import AWSRequest
from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.botocore import BotocoreInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import Event, ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SpanExporter, SpanExportResult

SERVICE_NAME = "study-planner-api"
REDACTED = "[REDACTED]"

# Attribute keys that carry learner or model content. Removed when TRACE_CONTENT=false.
_CONTENT_KEY = re.compile(
    r"(\.body$|messages|prompt|completion|content|system_instructions|tool\.call\.(arguments|result)"
    r"|retrieval\.query)"
)
# Attribute keys whose values are always secret.
_SECRET_KEY = re.compile(r"(authorization|cookie|x-amz-security-token|api[_-]?key)", re.IGNORECASE)
# Secret-looking values, redacted wherever they appear.
_SECRET_VALUE = re.compile(
    r"(?i)(\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
    r"|\b[sp]k-lf-[A-Za-z0-9-]+"
    r"|\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]+"
    r"|\bgithub_pat_[A-Za-z0-9_]{20,}|\bgh[pousr]_[A-Za-z0-9]{30,}"  # GitHub tokens (Slice 5b)
    r"|\bAIza[0-9A-Za-z_-]{35}"  # Google API keys: the YouTube key (Slice 5f)
    r"|(?:aws_secret_access_key|aws_session_token)\W+\S+)"
)


class TelemetryConfigurationError(ValueError):
    """Raised at startup when tracing settings are invalid."""


def _clean(key: str, value: Any, capture_content: bool) -> tuple[bool, Any]:
    if not capture_content and _CONTENT_KEY.search(key):
        return False, None
    if _SECRET_KEY.search(key):
        return True, REDACTED
    if isinstance(value, str):
        return True, _SECRET_VALUE.sub(REDACTED, value)
    return True, value


def _clean_attributes(
    attributes: Mapping[str, Any] | None, capture_content: bool
) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, value in (attributes or {}).items():
        keep, safe = _clean(key, value, capture_content)
        if keep:
            cleaned[key] = safe
    return cleaned


class SanitizingSpanExporter(SpanExporter):
    """Redacts secrets from every span and drops content when capture is off, then delegates."""

    def __init__(self, delegate: SpanExporter, capture_content: bool) -> None:
        self._delegate = delegate
        self.capture_content = capture_content

    def _sanitize(self, span: ReadableSpan) -> ReadableSpan:
        events = [
            Event(event.name, _clean_attributes(event.attributes, True), event.timestamp)
            for event in span.events
            if self.capture_content or not event.name.startswith("gen_ai.")
        ]
        return ReadableSpan(
            name=span.name,
            context=span.context,
            parent=span.parent,
            resource=span.resource,
            attributes=_clean_attributes(span.attributes, self.capture_content),
            events=events,
            links=span.links,
            kind=span.kind,
            status=span.status,
            start_time=span.start_time,
            end_time=span.end_time,
            instrumentation_scope=span.instrumentation_scope,
        )

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        return self._delegate.export([self._sanitize(span) for span in spans])

    def shutdown(self) -> None:
        self._delegate.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self._delegate.force_flush(timeout_millis)


def _capture_content(env: Mapping[str, str]) -> bool:
    value = env.get("TRACE_CONTENT", "true").strip().lower()
    if value not in ("true", "false"):
        raise TelemetryConfigurationError("TRACE_CONTENT must be true or false")
    return value == "true"


def build_tracer_provider(
    env: Mapping[str, str], service_name: str = SERVICE_NAME
) -> TracerProvider | None:
    """Return a provider exporting OTLP to the collector, or None when tracing is not configured.

    Export runs in a background batch processor with a short timeout, so an unreachable
    collector never slows down or fails a learner's request.
    """
    endpoint = env.get("OTEL_EXPORTER_OTLP_ENDPOINT", "").strip()
    if not endpoint:
        return None
    capture = _capture_content(env)
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    service = env.get("OTEL_EXPORTER_SIGV4_SERVICE", "").strip()
    session = (
        SigV4Session(service, env.get("AWS_REGION", "us-east-2"), _default_credentials)
        if service
        else None
    )
    exporter = OTLPSpanExporter(
        endpoint=f"{endpoint.rstrip('/')}/v1/traces", timeout=2, session=session
    )
    provider.add_span_processor(BatchSpanProcessor(SanitizingSpanExporter(exporter, capture)))
    return provider


class SigV4Session(requests.Session):
    """Slice 7: OTLP over HTTPS straight to X-Ray (Transaction Search), signed with the role's
    credentials, from Lambda and the Runtime where no local collector runs."""

    def __init__(self, service: str, region: str, credentials: Callable[[], Any]) -> None:
        super().__init__()
        self._service = service
        self._region = region
        self._credentials = credentials

    def signed(self, prepared: requests.PreparedRequest) -> requests.PreparedRequest:
        request = AWSRequest(
            method=prepared.method,
            url=prepared.url,
            data=prepared.body,
            headers={"Content-Type": prepared.headers.get("Content-Type", "")},
        )
        SigV4Auth(self._credentials(), self._service, self._region).add_auth(request)
        prepared.headers.update(dict(request.headers.items()))
        return prepared

    def send(self, request: requests.PreparedRequest, **kwargs: Any) -> Any:
        return super().send(self.signed(request), **kwargs)


def _default_credentials() -> Any:  # pragma: no cover - the role's credentials in the cloud
    credentials = boto3.Session().get_credentials()
    return credentials.get_frozen_credentials() if credentials else None


_installed = False


def install_telemetry(provider: TracerProvider) -> None:
    """Make the provider global (used by Strands and our spans) and trace AWS SDK calls. Once."""
    global _installed
    if _installed:
        return
    trace.set_tracer_provider(provider)
    BotocoreInstrumentor().instrument(tracer_provider=provider)  # type: ignore[no-untyped-call]
    _installed = True
