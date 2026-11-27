"""The AgentCore Runtime contract for the Strands agents (Slice 7): `GET /ping` and
`POST /invocations` on port 8080. Each invocation runs one agent in this process, with tools
rebuilt from the request (see agent_runtime.dispatch)."""

import os
from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from opentelemetry import context, propagate, trace

from study_planner_api.agent_runtime import dispatch
from study_planner_api.course_material_backend import course_material_factory
from study_planner_api.curricula import list_curricula
from study_planner_api.explainer import Searcher, ToolGateway
from study_planner_api.logging_config import configure_logging
from study_planner_api.providers import AgentFactory
from study_planner_api.telemetry import build_tracer_provider, install_telemetry
from study_planner_api.tool_gateway import tool_gateway_factory

PORT = 8080
SERVICE_NAME = "study-planner-agents"
tracer = trace.get_tracer("study_planner_api.agent_server")


def create_agent_app(env: Mapping[str, str]) -> FastAPI:
    """The Runtime's app. The agents run here, never in another Runtime (AGENTS_BACKEND=local)."""
    configure_logging(env)
    settings = {**env, "AGENTS_BACKEND": "local"}
    agents = AgentFactory(settings)
    subjects = [curriculum.subject_id for curriculum in list_curricula()]
    make_tools = tool_gateway_factory(settings, subjects)
    shared: list[Any] = []

    def tools() -> ToolGateway:
        if not shared:
            shared.append(make_tools())
        tool_gateway: ToolGateway = shared[0]
        return tool_gateway

    make_material = course_material_factory(settings, lambda: None, tools)
    material_cache: list[Searcher] = []

    def material() -> Searcher:
        if not material_cache:
            material_cache.append(make_material())
        return material_cache[0]

    provider = build_tracer_provider(settings, service_name=SERVICE_NAME)
    if provider is not None:  # pragma: no cover - exported only in the cloud
        install_telemetry(provider)
    app = FastAPI(title="Study Planner agents")
    app.state.agents = agents

    @app.get("/ping")
    def ping() -> dict[str, str]:
        return {"status": "Healthy"}

    def traced(payload: dict[str, Any], parent: Any) -> dict[str, Any]:
        """One invocation inside the API's trace (the W3C traceparent from the API)."""
        token = context.attach(parent)
        try:
            with tracer.start_as_current_span("agent.invoke") as span:
                span.set_attribute("agent.name", str(payload.get("agent")))
                result: dict[str, Any] = dispatch(payload, agents.for_model, material, tools)
                return result
        finally:
            context.detach(token)

    @app.post("/invocations")
    async def invocations(request: Request) -> dict[str, Any]:
        payload = await request.json()
        carrier = dict(request.headers)
        if isinstance(payload.get("traceparent"), str):
            carrier["traceparent"] = payload["traceparent"]  # sent by the API's RuntimeClient
        parent = propagate.extract(carrier)
        answer: dict[str, Any] = await run_in_threadpool(traced, payload, parent)
        return answer

    return app


def main() -> None:  # pragma: no cover - the Runtime's entry point (runtime_main.py)
    import uvicorn

    uvicorn.run(create_agent_app(os.environ), host="0.0.0.0", port=PORT)  # noqa: S104
