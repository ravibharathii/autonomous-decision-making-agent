"""Slice 5e retry probe (AC-03): does a real model fix a curriculum when told the exact errors?

The cloud check's models were all valid on attempt 1, so this sends each model the retry
request directly: a broken proposal (an unknown prerequisite, a self prerequisite, an ID that
breaks the pattern) and the code checks' exact errors. Pass if the answer has no errors.
Runs with the caller's AWS credentials. Cost: under $0.01 for four models.

Usage: uv run python scripts/curriculum_retry_probe.py [invoke_id ...]
"""

import sys
import threading
import time

import boto3
import botocore.config
from strands.models.bedrock import BedrockModel

from study_planner_api.curriculum_generator import (
    ConverseCurriculumGenerator,
    CurriculumGenerator,
    CurriculumProposal,
    GenerationRequest,
    ProposedTopic,
    StrandsCurriculumGenerator,
    proposal_errors,
)
from study_planner_api.model_catalog import catalog_model

REGION = "us-east-2"
MODELS = [
    "us.anthropic.claude-haiku-4-5-20251001-v1:0",
    "qwen.qwen3-235b-a22b-2507-v1:0",
    "us.amazon.nova-2-lite-v1:0",
    "openai.gpt-oss-120b-1:0",
]
BROKEN = CurriculumProposal(
    topics=[
        ProposedTopic(topic_id="kubernetes-basics", title="Kubernetes basics", prerequisites=[]),
        ProposedTopic(topic_id="controllers", title="Controllers", prerequisites=["crd"]),
        ProposedTopic(
            topic_id="operator-pattern",
            title="The operator pattern",
            prerequisites=["operator-pattern"],
        ),
        ProposedTopic(
            topic_id="Operator_Testing", title="Operator testing", prerequisites=["controllers"]
        ),
    ]
)


def generator(model_id: str) -> CurriculumGenerator:
    if catalog_model(model_id).native_structured_output:
        client = boto3.client(
            "bedrock-runtime", region_name=REGION, config=botocore.config.Config(read_timeout=60)
        )
        return ConverseCurriculumGenerator(lambda: client, model_id)
    model = BedrockModel(region_name=REGION, model_id=model_id, max_tokens=4096)
    return StrandsCurriculumGenerator(model, "bedrock", model_id)


def main(models: list[str]) -> None:
    errors = tuple(proposal_errors(BROKEN))
    print("errors sent:", *errors, sep="\n  ")
    print("model | method | fixed | remaining errors | topics | seconds | in/out tokens")
    for model_id in models:
        chosen = generator(model_id)
        request = GenerationRequest(
            "Kubernetes operators", "Write and test my first operator", BROKEN, errors
        )
        started = time.perf_counter()
        try:
            result = chosen.generate(request, threading.Event())
        except Exception as error:  # report and continue: this is a probe
            print(f"{model_id} | {chosen.method} | error | {type(error).__name__}: {error}")
            continue
        remaining = proposal_errors(result.proposal)
        seconds = round(time.perf_counter() - started, 1)
        print(
            f"{model_id} | {chosen.method} | {not remaining} | {remaining or '-'} | "
            f"{len(result.proposal.topics)} | {seconds} | "
            f"{result.input_tokens}/{result.output_tokens}"
        )


if __name__ == "__main__":
    main(sys.argv[1:] or MODELS)
