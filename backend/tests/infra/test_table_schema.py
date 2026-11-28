"""The plan table in Terraform matches the definition the app and DynamoDB Local use."""

import re
from pathlib import Path

from study_planner_api.table_schema import LIST_ATTRIBUTES, PLANS_BY_LEARNER, table_definition

MAIN_TF = Path(__file__).resolve().parents[3] / "infra" / "baseline" / "main.tf"


def _plans_table() -> str:
    text = MAIN_TF.read_text()
    start = text.index('resource "aws_dynamodb_table" "plans"')
    return text[start : text.index("\n}\n", start)]


def test_terraform_declares_the_same_index_as_the_code() -> None:
    table = _plans_table()
    index = table_definition("t")["GlobalSecondaryIndexes"][0]

    assert f'name               = "{PLANS_BY_LEARNER}"' in table
    assert 'projection_type    = "INCLUDE"' in table
    keys = re.findall(r'attribute_name = "(\w+)"\s+key_type\s+= "(\w+)"', table)
    assert keys == [(k["AttributeName"], k["KeyType"]) for k in index["KeySchema"]]
    projected = re.search(r"non_key_attributes = \[(.*?)\]", table)
    assert projected is not None
    assert tuple(re.findall(r'"(\w+)"', projected.group(1))) == LIST_ATTRIBUTES


def test_terraform_declares_every_key_attribute_as_a_string() -> None:
    declared = re.findall(r'attribute \{\s+name = "(\w+)"\s+type = "(\w+)"', _plans_table())

    assert declared == [
        (a["AttributeName"], a["AttributeType"])
        for a in table_definition("t")["AttributeDefinitions"]
    ]
