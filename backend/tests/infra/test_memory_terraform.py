"""The AgentCore Memory in Terraform matches what the app reads and writes (Slice 4b, AC-08)."""

import re
from pathlib import Path

from study_planner_api.learner_memory import NAMESPACE_TEMPLATE

BASELINE = Path(__file__).resolve().parents[3] / "infra" / "baseline"


def test_the_strategy_namespace_is_the_one_the_app_searches() -> None:
    memory = (BASELINE / "memory.tf").read_text()

    assert re.search(r'type\s+= "USER_PREFERENCE"', memory)
    assert f'namespace_templates = ["{NAMESPACE_TEMPLATE}"]' in memory
    assert re.search(r"event_expiry_duration = 30\b", memory)


def test_the_app_may_use_only_this_memory_and_only_its_data() -> None:
    main = (BASELINE / "main.tf").read_text()
    found = re.search(r'Sid\s+= "LearnerMemoryDataOnly"(.*?)\}', main, re.S)
    assert found is not None
    statement = found.group(1)

    actions = set(re.findall(r'"bedrock-agentcore:(\w+)"', statement))
    assert actions == {
        "CreateEvent",
        "ListEvents",
        "DeleteEvent",
        "ListSessions",
        "RetrieveMemoryRecords",
        "ListMemoryRecords",
        "BatchDeleteMemoryRecords",
    }
    assert "Resource = aws_bedrockagentcore_memory.learners.arn" in statement
