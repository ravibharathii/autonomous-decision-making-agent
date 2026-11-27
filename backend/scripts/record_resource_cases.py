"""Slice 6a: record real search results for the resources evaluation suite, once.

Runs the 5f searches (YouTube through the Gateway, Open Library and Wikipedia through the tool
Lambda, the course catalog) for 12 fixed topics and writes resources_v1.jsonl, so the suite can
replay them: no quota, repeatable, and it measures the picker, not the internet.
Run as the app role with TOOLS_BACKEND=gateway and GATEWAY_URL set. Cost: 12 YouTube searches
(1,200 of 10,000 daily units), no model calls.

Usage: uv run python scripts/record_resource_cases.py
"""

import json
import os
from dataclasses import asdict
from pathlib import Path

from study_planner_api.resources import InMemoryQuota, _search, search_words
from study_planner_api.tool_gateway import tool_gateway_factory

OUT = Path(__file__).resolve().parents[1] / "src/study_planner_evals/datasets/resources_v1.jsonl"
TOPICS = [
    ("AWS Bedrock AgentCore", "Deploy my agent to AgentCore Runtime", "Agent Fundamentals"),
    ("AWS Bedrock AgentCore", "Deploy my agent to AgentCore Runtime", "Strands Fundamentals"),
    ("AWS Bedrock AgentCore", "Remember each user's preferences", "AgentCore Memory"),
    ("Kubernetes operators", "Write and test my first operator", "Kubernetes basics"),
    ("Kubernetes operators", "Write and test my first operator", "Custom resources"),
    ("Kubernetes operators", "Write and test my first operator", "Controllers"),
    ("Music theory", "Write chord progressions for my songs", "Scales and keys"),
    ("Music theory", "Write chord progressions for my songs", "Chord construction"),
    ("Music theory", "Write chord progressions for my songs", "Rhythm and meter"),
    ("Sourdough baking", "Bake a reliable weekly loaf", "Starter basics"),
    ("Sourdough baking", "Bake a reliable weekly loaf", "Bulk fermentation"),
    ("Sourdough baking", "Bake a reliable weekly loaf", "Shaping and scoring"),
]


def main() -> None:
    tools = tool_gateway_factory(os.environ, ["aws-bedrock-agentcore", "azure-ai-foundry"])()
    lines = []
    for number, (subject, goal, topic) in enumerate(TOPICS, start=1):
        candidates, missing, videos = _search(tools, search_words(topic, subject), InMemoryQuota())
        print(f"{topic}: {len(candidates)} results, missing={missing}, videos={videos}")
        lines.append(
            json.dumps(
                {
                    "id": f"resources-{number:02d}",
                    "subject_name": subject,
                    "goal": goal,
                    "topic_title": topic,
                    "candidates": [asdict(c) for c in candidates],
                }
            )
        )
    OUT.write_text("\n".join(lines) + "\n")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
