"""Build the evaluation context from the environment (Slice 6a): the same factories the API
uses, so the agents under test are the agents learners get."""

from collections.abc import Mapping
from typing import Any

import boto3
import botocore.config

from study_planner_api.course_material_backend import course_material_factory
from study_planner_api.curricula import list_curricula
from study_planner_api.dynamodb_repository import table_factory
from study_planner_api.guardrail import FakeGuardrail, Guard, guard_from
from study_planner_api.model_catalog import prices_factory
from study_planner_api.providers import AgentFactory, planner_timeout_seconds
from study_planner_api.tool_gateway import tool_gateway_factory
from study_planner_evals.judge import JUDGE_MODEL, SECOND_JUDGE_MODEL, ConverseJudge, FakeJudge
from study_planner_evals.suites import EmptySearcher, EvalContext


def build_context(model_id: str, fake: bool, env: Mapping[str, str], run_id: str) -> EvalContext:
    if fake:
        return EvalContext(
            model_id,
            AgentFactory({"MODEL_PROVIDER": "fake"}).for_model(model_id),
            EmptySearcher(),
            None,
            None,
            (FakeJudge(),),
            5.0,
            run_id,
            Guard(FakeGuardrail(), "detect"),  # Slice 6b: the keyword rules, recorded only
        )
    subjects = [c.subject_id for c in list_curricula()]
    shared = tool_gateway_factory(env, subjects)()
    material = course_material_factory(env, table_factory(env), lambda: shared)()
    region = env.get("BEDROCK_REGION", "us-east-2")
    client = judge_client(region)
    judges = [ConverseJudge(lambda: client, JUDGE_MODEL)]
    if model_id == JUDGE_MODEL:
        judges.append(ConverseJudge(lambda: client, SECOND_JUDGE_MODEL))
    return EvalContext(
        model_id,
        AgentFactory(env).for_model(model_id),
        material,
        shared,
        prices_factory(env)().prices(),
        tuple(judges),
        planner_timeout_seconds(env),
        run_id,
        guard_from(env, "bedrock"),  # GUARDRAIL_MODE; run-evals.sh defaults it to detect
    )


def judge_client(region: str) -> Any:
    """The judge's own client: adaptive retries, so it slows down when Bedrock throttles."""
    return boto3.client(
        "bedrock-runtime",
        region_name=region,
        config=botocore.config.Config(
            read_timeout=60, retries={"mode": "adaptive", "max_attempts": 4}
        ),
    )
