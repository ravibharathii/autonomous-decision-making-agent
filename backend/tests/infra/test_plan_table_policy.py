"""The app may change items only in its own plan table (Slice 4c, AC-08)."""

import re
from pathlib import Path

MAIN_TF = Path(__file__).resolve().parents[3] / "infra" / "baseline" / "main.tf"


def test_the_app_may_move_the_version_pointer_in_its_table_only() -> None:
    found = re.search(r'Sid\s+= "PlanTableOnly"(.*?)\}', MAIN_TF.read_text(), re.S)
    assert found is not None
    statement = found.group(1)

    assert set(re.findall(r'"dynamodb:(\w+)"', statement)) == {
        "GetItem",
        "PutItem",
        "UpdateItem",
        "Query",
        "ConditionCheckItem",
        "DescribeTable",
    }
    assert "Resource = aws_dynamodb_table.plans.arn" in statement
