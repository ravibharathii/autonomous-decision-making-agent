"""The plan table's keys and its one secondary index, shared by tests and local setup.

Terraform (infra/baseline/main.tf) declares the same table in AWS; a test keeps them aligned.
"""

from typing import Any

PLANS_BY_LEARNER = "plans-by-learner"
LIST_ATTRIBUTES = ("plan_id", "subject_id", "goal", "status", "created_at")

_ATTRIBUTES = [
    {"AttributeName": name, "AttributeType": "S"} for name in ("PK", "SK", "GSI1PK", "GSI1SK")
]
PLANS_BY_LEARNER_INDEX: dict[str, Any] = {
    "IndexName": PLANS_BY_LEARNER,
    "KeySchema": [
        {"AttributeName": "GSI1PK", "KeyType": "HASH"},
        {"AttributeName": "GSI1SK", "KeyType": "RANGE"},
    ],
    "Projection": {"ProjectionType": "INCLUDE", "NonKeyAttributes": list(LIST_ATTRIBUTES)},
}


def table_definition(table_name: str) -> dict[str, Any]:
    """Arguments for DynamoDB CreateTable: plan keys plus the plans-by-learner index."""
    return {
        "TableName": table_name,
        "KeySchema": [
            {"AttributeName": "PK", "KeyType": "HASH"},
            {"AttributeName": "SK", "KeyType": "RANGE"},
        ],
        "AttributeDefinitions": list(_ATTRIBUTES),
        "BillingMode": "PAY_PER_REQUEST",
        "GlobalSecondaryIndexes": [PLANS_BY_LEARNER_INDEX],
    }


def ensure_plans_index(client: Any, table_name: str) -> bool:
    """Add the index to a table created before Slice 4a; return whether it was added."""
    table = client.describe_table(TableName=table_name)["Table"]
    names = {index["IndexName"] for index in table.get("GlobalSecondaryIndexes", [])}
    if PLANS_BY_LEARNER in names:
        return False
    client.update_table(
        TableName=table_name,
        AttributeDefinitions=list(_ATTRIBUTES),
        GlobalSecondaryIndexUpdates=[{"Create": PLANS_BY_LEARNER_INDEX}],
    )
    client.get_waiter("table_exists").wait(TableName=table_name)
    return True
