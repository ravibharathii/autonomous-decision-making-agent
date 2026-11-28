"""Slice 5c capability probe (AC-01): can each candidate model run our agents?

Two checks per model, with the caller's AWS credentials (the owner's, not the app role):
  1. tool use: one Converse call offering one tool; pass if the model calls it with valid input,
     then answers after the tool result;
  2. structured output: the same Strands path the agents use (BedrockModel + a Pydantic schema).
Prints one JSON line per model and a summary table. Cost: about $0.01 for ten models.

  3. (--native, Slice 5d) Bedrock structured outputs: outputConfig.textFormat json_schema with an
     enum; pass if the answer parses and is one of the enum values.

Usage: uv run python scripts/model_probe.py [--native] [invoke_id ...]
"""

import json
import sys
import time
from pathlib import Path
from typing import Any

import boto3
import botocore.config
from pydantic import BaseModel
from strands import Agent
from strands.models.bedrock import BedrockModel

REGION = "us-east-2"
CATALOG_FILE = (
    Path(__file__).resolve().parents[1] / "src" / "study_planner_api" / "model_catalog.json"
)
CANDIDATES = [
    "us.anthropic.claude-haiku-4-5-20251001-v1:0",
    "us.amazon.nova-2-lite-v1:0",
    "openai.gpt-oss-120b-1:0",
    "openai.gpt-oss-20b-1:0",
    "qwen.qwen3-235b-a22b-2507-v1:0",
    "qwen.qwen3-32b-v1:0",
    "us.meta.llama4-maverick-17b-instruct-v1:0",
    "deepseek.v3.2",
    "mistral.mistral-large-3-675b-instruct",
    "moonshotai.kimi-k2.5",
]
TOOL = {
    "toolSpec": {
        "name": "search_course_material",
        "description": "Search approved course material. Returns passages.",
        "inputSchema": {
            "json": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "What to look for"}},
                "required": ["query"],
            }
        },
    }
}


class Weight(BaseModel):
    topic_id: str
    weight: int


def tool_use(client: Any, model_id: str) -> dict[str, Any]:
    messages: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": [
                {
                    "text": "Use the search tool once to find material about AgentCore Gateway, "
                    "then answer in one sentence."
                }
            ],
        }
    ]
    started = time.perf_counter()
    first = client.converse(
        modelId=model_id,
        messages=messages,
        system=[{"text": "You are a study assistant. Use tools when asked."}],
        toolConfig={"tools": [TOOL]},
        inferenceConfig={"maxTokens": 400},
    )
    calls = [b["toolUse"] for b in first["output"]["message"]["content"] if "toolUse" in b]
    if first["stopReason"] != "tool_use" or not calls or "query" not in calls[0]["input"]:
        return {"tool_use": False, "detail": f"stopReason={first['stopReason']}"}
    messages.append(first["output"]["message"])
    messages.append(
        {
            "role": "user",
            "content": [
                {
                    "toolResult": {
                        "toolUseId": calls[0]["toolUseId"],
                        "content": [{"text": "Gateway exposes tools to agents over MCP."}],
                    }
                }
            ],
        }
    )
    second = client.converse(
        modelId=model_id,
        messages=messages,
        system=[{"text": "You are a study assistant. Use tools when asked."}],
        toolConfig={"tools": [TOOL]},
        inferenceConfig={"maxTokens": 400},
    )
    usage = [first["usage"], second["usage"]]
    return {
        "tool_use": second["stopReason"] == "end_turn",
        "latency_ms": round((time.perf_counter() - started) * 1000),
        "input_tokens": sum(u["inputTokens"] for u in usage),
        "output_tokens": sum(u["outputTokens"] for u in usage),
    }


def structured(model_id: str) -> dict[str, Any]:
    agent = Agent(
        model=BedrockModel(model_id=model_id, region_name=REGION, max_tokens=400),
        callback_handler=None,
    )
    started = time.perf_counter()
    result = agent(
        "Give the topic 'agentcore-gateway' a weight from 1 to 10 for a learner who wants to "
        "learn AgentCore Gateway.",
        structured_output_model=Weight,
    )
    output = result.structured_output
    return {
        "structured": isinstance(output, Weight) and output.topic_id == "agentcore-gateway",
        "structured_ms": round((time.perf_counter() - started) * 1000),
    }


FOCUS_SCHEMA = {
    "type": "object",
    "properties": {
        "focus_topic_id": {
            "type": "string",
            "enum": ["agentcore-gateway", "agentcore-memory", "agentcore-runtime", "whole_subject"],
        },
        "reason": {"type": "string"},
    },
    "required": ["focus_topic_id", "reason"],
    "additionalProperties": False,
}


def native(client: Any, model_id: str) -> dict[str, Any]:
    started = time.perf_counter()
    response = client.converse(
        modelId=model_id,
        messages=[
            {
                "role": "user",
                "content": [{"text": "Goal: learn AgentCore Gateway. Pick the focus topic."}],
            }
        ],
        inferenceConfig={"maxTokens": 300},
        outputConfig={
            "textFormat": {
                "type": "json_schema",
                "structure": {
                    "jsonSchema": {
                        "schema": json.dumps(FOCUS_SCHEMA),
                        "name": "focus_choice",
                        "description": "The curated topic that best matches the goal",
                    }
                },
            }
        },
    )
    text = "".join(b.get("text", "") for b in response["output"]["message"]["content"])
    answer = json.loads(text)
    return {
        "native": answer["focus_topic_id"] in FOCUS_SCHEMA["properties"]["focus_topic_id"]["enum"],
        "native_ms": round((time.perf_counter() - started) * 1000),
        "native_answer": answer["focus_topic_id"],
    }


def native_probe(client: Any, model_id: str) -> dict[str, Any]:
    row: dict[str, Any] = {"model": model_id}
    try:
        row.update(native(client, model_id))
    except Exception as error:
        row["native"] = False
        row["error"] = f"{type(error).__name__}: {str(error)[:160]}"
    return row


def probe(client: Any, model_id: str) -> dict[str, Any]:
    row: dict[str, Any] = {"model": model_id}
    for check in (lambda: tool_use(client, model_id), lambda: structured(model_id)):
        try:
            row.update(check())
        except Exception as error:  # a probe records failures, it does not stop
            row.setdefault("error", f"{type(error).__name__}: {str(error)[:160]}")
    row["pass"] = bool(row.get("tool_use") and row.get("structured"))
    return row


def main(models: list[str]) -> int:
    client = boto3.client(
        "bedrock-runtime",
        region_name=REGION,
        config=botocore.config.Config(read_timeout=150),  # first use compiles the grammar
    )
    if models[:1] == ["--native"]:
        catalog = [m["model_id"] for m in json.loads(CATALOG_FILE.read_text())["models"]]
        for model in models[1:] or catalog:
            print(json.dumps(native_probe(client, model)), flush=True)
        return 0
    rows = [probe(client, model) for model in models or CANDIDATES]
    for row in rows:
        print(json.dumps(row))
    print("\nmodel | tool use | structured | ms | tokens in/out | pass")
    for r in rows:
        print(
            f"{r['model']} | {r.get('tool_use')} | {r.get('structured')} | {r.get('latency_ms')} "
            f"| {r.get('input_tokens')}/{r.get('output_tokens')} | {r['pass']}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
