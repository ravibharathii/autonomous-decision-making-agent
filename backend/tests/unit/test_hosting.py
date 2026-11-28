"""Slice 7: what changes when the API runs on Lambda and the agents in AgentCore Runtime: the
Runtime's HTTP contract, the agents backend switch, the learner session, search-only course
material and SigV4-signed trace export (AC-01, AC-02, AC-05)."""

from typing import Any

import pytest
import requests
from fastapi.testclient import TestClient

from study_planner_api import agent_server, telemetry
from study_planner_api.agent_runtime import (
    SESSION,
    RuntimeChooser,
    RuntimeDrafter,
    RuntimeExplainer,
    learner_session,
)
from study_planner_api.course_material import CourseMaterialError, SourceUpload
from study_planner_api.course_material_backend import (
    CourseMaterialConfigurationError,
    course_material_factory,
)
from study_planner_api.main import create_app
from study_planner_api.providers import AgentFactory, ProviderConfigurationError
from tests.doubles import LEARNER_HEADERS, FakePlanRepository, material_service

CLOUD = {
    "MODEL_PROVIDER": "bedrock",
    "BEDROCK_REGION": "us-east-2",
    "AGENTS_BACKEND": "runtime",
    "AGENT_RUNTIME_ARN": "arn:aws:bedrock-agentcore:us-east-2:1:runtime/study_planner_agents-x",
}


# --- AC-01: the Runtime's HTTP contract --------------------------------------------------------


def test_the_runtime_server_answers_ping_and_invocations(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, Any]] = []

    def fake_dispatch(payload: dict[str, Any], *args: Any) -> dict[str, Any]:
        seen.append(payload)
        return {"text": {"title": "t", "body": "b"}}

    monkeypatch.setattr(agent_server, "dispatch", fake_dispatch)
    client = TestClient(agent_server.create_agent_app({"MODEL_PROVIDER": "fake"}))

    assert client.get("/ping").json() == {"status": "Healthy"}
    answer = client.post("/invocations", json={"agent": "draft", "model_id": "m"})
    assert answer.status_code == 200 and answer.json()["text"]["title"] == "t"
    assert seen == [{"agent": "draft", "model_id": "m"}]


def test_the_runtime_server_runs_the_agents_in_process() -> None:
    client = TestClient(agent_server.create_agent_app({"MODEL_PROVIDER": "fake"}))
    draft = {
        "subject_name": "AgentCore",
        "goal": "Deploy",
        "done": ["Basics"],
        "next_up": ["Runtime"],
        "total_topics": 2,
        "note": None,
        "links": [],
    }

    answer = client.post("/invocations", json={"agent": "draft", "model_id": "m", "request": draft})

    assert answer.json()["text"]["title"]


def test_the_runtime_server_never_calls_itself() -> None:
    app = agent_server.create_agent_app({**CLOUD, "MODEL_PROVIDER": "fake"})
    assert app.state.agents.runs_in_process  # AGENTS_BACKEND is ignored inside the Runtime


# --- AC-02: the agents backend switch ---------------------------------------------------------


def test_runtime_agents_on_bedrock_and_in_process_otherwise() -> None:
    hosted = AgentFactory(CLOUD).for_model("us.anthropic.claude-haiku-4-5-20251001-v1:0")
    assert isinstance(hosted.explainer, RuntimeExplainer)
    assert isinstance(hosted.chooser, RuntimeChooser)
    assert isinstance(hosted.drafter, RuntimeDrafter)
    assert hosted.explainer.model_id == "us.anthropic.claude-haiku-4-5-20251001-v1:0"
    local = AgentFactory({"MODEL_PROVIDER": "bedrock"}).for_model("deepseek.v3.2")
    assert not isinstance(local.explainer, RuntimeExplainer)
    assert AgentFactory({"MODEL_PROVIDER": "fake", "AGENTS_BACKEND": "runtime"}).runs_in_process


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({**CLOUD, "AGENT_RUNTIME_ARN": ""}, "AGENT_RUNTIME_ARN"),
        ({**CLOUD, "AGENTS_BACKEND": "lambda"}, "AGENTS_BACKEND"),
    ],
)
def test_bad_agent_settings_stop_startup(env: dict[str, str], message: str) -> None:
    with pytest.raises(ProviderConfigurationError, match=message):
        AgentFactory(env)


# --- AC-01: one Runtime session per learner -------------------------------------------------


def test_each_request_runs_in_its_learner_s_session() -> None:
    seen: list[str | None] = []
    app = create_app(FakePlanRepository(), tracer_provider=None, course_material=material_service())

    @app.get("/session-probe")
    def probe() -> dict[str, str]:
        seen.append(SESSION.get())
        return {}

    with TestClient(app) as client:
        client.get("/session-probe", headers=LEARNER_HEADERS)
        client.get("/session-probe")

    assert seen == [learner_session(LEARNER_HEADERS["X-Learner-Id"]), None]


# --- AC-02: course material in hosted code: search only ---------------------------------------


def test_the_gateway_backend_searches_and_refuses_uploads() -> None:
    class Tools:
        def call(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
            return {"results": []}

    env = {"COURSE_MATERIAL_BACKEND": "gateway", "TOOLS_BACKEND": "gateway"}
    service = course_material_factory(env, lambda: None, Tools)()

    assert service.search("aws-bedrock-agentcore", "runtime", 3) == []
    upload = SourceUpload(
        "aws-bedrock-agentcore", "T", "https://docs.aws.amazon.com/x", "v1", "a.md", b"x"
    )
    with pytest.raises(CourseMaterialError, match="admin"):
        service.register_source(upload)
    with pytest.raises(CourseMaterialError, match="admin"):
        service.start_ingestion()
    with pytest.raises(CourseMaterialConfigurationError, match="TOOLS_BACKEND=gateway"):
        course_material_factory({"COURSE_MATERIAL_BACKEND": "gateway"}, lambda: None, Tools)


# --- AC-05: traces from Lambda and the Runtime, signed for X-Ray --------------------------------


def test_signed_export_to_xray(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = telemetry.build_tracer_provider(
        {
            "OTEL_EXPORTER_OTLP_ENDPOINT": "https://xray.us-east-2.amazonaws.com",
            "OTEL_EXPORTER_SIGV4_SERVICE": "xray",
            "AWS_REGION": "us-east-2",
        }
    )
    assert provider is not None
    session = telemetry.SigV4Session("xray", "us-east-2", lambda: _credentials())
    prepared = session.prepare_request(
        requests.Request("POST", "https://xray.us-east-2.amazonaws.com/v1/traces", data=b"x")
    )
    signed = session.signed(prepared)
    assert signed.headers["Authorization"].startswith("AWS4-HMAC-SHA256")
    assert "xray/aws4_request" in signed.headers["Authorization"]
    assert signed.headers["X-Amz-Security-Token"] == "token"


def test_send_signs_every_request(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[requests.PreparedRequest] = []
    monkeypatch.setattr(requests.Session, "send", lambda self, request, **kw: sent.append(request))
    session = telemetry.SigV4Session("xray", "us-east-2", lambda: _credentials())

    session.post("https://xray.us-east-2.amazonaws.com/v1/traces", data=b"spans")

    assert sent and sent[0].headers["Authorization"].startswith("AWS4-HMAC-SHA256")


def _credentials() -> Any:
    from botocore.credentials import Credentials

    return Credentials("AKIDEXAMPLE", "secret", "token")


def test_an_explain_invocation_builds_its_search_and_lookup_once(tmp_path: Any) -> None:
    env = {"MODEL_PROVIDER": "fake", "COURSE_MATERIAL_DIR": str(tmp_path)}
    client = TestClient(agent_server.create_agent_app(env))
    request = {
        "subject_name": "AWS Bedrock AgentCore",
        "goal": "Deploy",
        "topic_ids": ["agent-fundamentals"],
        "weekly_minutes": 180,
        "target_weeks": 4,
        "revision_reason": None,
        "topic_titles": [],
    }
    payload = {
        "agent": "explain",
        "model_id": "m",
        "request": request,
        "subject_id": "aws-bedrock-agentcore",
        "updates": True,
    }

    first = client.post("/invocations", json=payload).json()
    second = client.post("/invocations", json=payload).json()

    assert "explanation" in first and first["searches"] >= 1
    assert second["searches"] == first["searches"]


def test_the_runtime_continues_the_api_s_trace(monkeypatch: pytest.MonkeyPatch) -> None:
    from opentelemetry import trace

    seen: list[int] = []

    def fake_dispatch(payload: dict[str, Any], *args: Any) -> dict[str, Any]:
        seen.append(trace.get_current_span().get_span_context().trace_id)
        return {}

    monkeypatch.setattr(agent_server, "dispatch", fake_dispatch)
    client = TestClient(agent_server.create_agent_app({"MODEL_PROVIDER": "fake"}))
    parent = "00-0af7651916cd43dd8448eb211c80319c-b7ad6b7169203331-01"

    client.post("/invocations", json={"agent": "draft"}, headers={"traceparent": parent})
    client.post("/invocations", json={"agent": "draft", "traceparent": parent})

    assert seen == [0x0AF7651916CD43DD8448EB211C80319C] * 2  # from a header, or the payload


def test_hosted_spans_name_their_service() -> None:
    settings = {"OTEL_EXPORTER_OTLP_ENDPOINT": "http://127.0.0.1:4318"}
    provider = telemetry.build_tracer_provider(settings, service_name="study-planner-agents")
    assert provider is not None
    assert provider.resource.attributes["service.name"] == "study-planner-agents"
