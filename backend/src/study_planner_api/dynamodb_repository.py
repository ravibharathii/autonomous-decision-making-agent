"""DynamoDB implementation of authoritative plan persistence."""

import base64
import binascii
import json
import os
from collections.abc import Callable, Mapping
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from study_planner_api.domain import (
    Citation,
    GenerationMetadata,
    PlanActivity,
    PlanPage,
    PlanSummary,
    StudyPlan,
    TopicProgress,
)
from study_planner_api.repository import (
    PLANS_PAGE_SIZE,
    InvalidCursorError,
    PlanAlreadyExistsError,
    PlanNotFoundError,
)
from study_planner_api.table_schema import PLANS_BY_LEARNER

_CURSOR_KEYS = {"PK", "SK", "GSI1PK", "GSI1SK"}


class RepositoryConfigurationError(ValueError):
    """Raised at startup when the data backend setting is invalid."""


class DynamoDBPlanRepository:
    """Store a plan as one metadata item and ordered activity items."""

    def __init__(self, table: Any) -> None:
        self._table = table

    @classmethod
    def from_environment(cls) -> "DynamoDBPlanRepository":
        """Build a repository from the process environment (see repository_factory)."""
        return repository_factory(os.environ)()

    def create(self, plan: StudyPlan) -> None:
        """Write the plan and activities in one conditional transaction."""
        partition_key = f"PLAN#{plan.plan_id}"
        metadata = {
            "PK": partition_key,
            "SK": "META",
            "entity_type": "PLAN",
            "plan_id": plan.plan_id,
            "correlation_id": plan.correlation_id,
            "version": plan.version,
            "status": plan.status,
            "subject_id": plan.subject_id,
            "goal": plan.goal,
            "weekly_minutes": plan.weekly_minutes,
            "target_weeks": plan.target_weeks,
        }
        if plan.generation is not None:
            metadata["generation"] = dict(plan.generation.__dict__)
        if plan.learner_id is not None and plan.created_at is not None:
            # Only plan items carry the index keys, so the index stays sparse.
            metadata["learner_id"] = plan.learner_id
            metadata["created_at"] = plan.created_at
            metadata["GSI1PK"] = _learner_key(plan.learner_id)
            metadata["GSI1SK"] = f"{plan.created_at}#{plan.plan_id}"
        transaction = [
            {
                "Put": {
                    "TableName": self._table.name,
                    "Item": metadata,
                    "ConditionExpression": "attribute_not_exists(PK)",
                }
            }
        ]
        transaction.extend(
            {
                "Put": {
                    "TableName": self._table.name,
                    "Item": _activity_item(partition_key, activity),
                }
            }
            for activity in plan.activities
        )
        try:
            self._table.meta.client.transact_write_items(TransactItems=transaction)
        except ClientError as error:
            if error.response["Error"]["Code"] == "TransactionCanceledException":
                raise PlanAlreadyExistsError(plan.plan_id) from error
            raise

    def get(self, plan_id: str) -> StudyPlan | None:
        """Read and reconstruct a complete plan partition."""
        response = self._table.query(
            KeyConditionExpression=Key("PK").eq(f"PLAN#{plan_id}"),
            ConsistentRead=True,
        )
        items = response.get("Items", [])
        metadata = next((item for item in items if item["SK"] == "META"), None)
        if metadata is None:
            return None
        activity_items = sorted(
            (item for item in items if item["entity_type"] == "ACTIVITY"),
            key=lambda item: item["sequence"],
        )
        return StudyPlan(
            plan_id=metadata["plan_id"],
            correlation_id=metadata["correlation_id"],
            version=_as_int(metadata["version"]),
            status=metadata["status"],
            subject_id=metadata["subject_id"],
            goal=metadata["goal"],
            weekly_minutes=_as_int(metadata["weekly_minutes"]),
            target_weeks=_as_int(metadata["target_weeks"]),
            activities=tuple(
                PlanActivity(
                    sequence=_as_int(item["sequence"]),
                    topic_id=item["topic_id"],
                    explanation=item.get("explanation"),
                    suggested_minutes=_optional_int(item.get("suggested_minutes")),
                    citations=tuple(Citation(**cited) for cited in item.get("citations", [])),
                )
                for item in activity_items
            ),
            generation=_generation(metadata.get("generation")),
            learner_id=metadata.get("learner_id"),
            created_at=metadata.get("created_at"),
            progress=tuple(
                TopicProgress(item["topic_id"], item["status"], item["updated_at"])
                for item in items
                if item["entity_type"] == "PROGRESS"
            ),
        )

    def list_by_learner(
        self, learner_id: str, cursor: str | None = None, limit: int = PLANS_PAGE_SIZE
    ) -> PlanPage:
        """Query the plans-by-learner index, newest first (eventually consistent)."""
        partition = _learner_key(learner_id)
        query: dict[str, Any] = {
            "IndexName": PLANS_BY_LEARNER,
            "KeyConditionExpression": Key("GSI1PK").eq(partition),
            "ScanIndexForward": False,
            "Limit": limit,
        }
        if cursor is not None:
            query["ExclusiveStartKey"] = _decode_cursor(cursor, partition)
        response = self._table.query(**query)
        last = response.get("LastEvaluatedKey")
        return PlanPage(
            plans=tuple(
                PlanSummary(
                    plan_id=item["plan_id"],
                    subject_id=item["subject_id"],
                    goal=item["goal"],
                    status=item["status"],
                    created_at=item["created_at"],
                )
                for item in response.get("Items", [])
            ),
            next_cursor=_encode_cursor(last) if last else None,
        )

    def record_progress(self, plan_id: str, learner_id: str, progress: TopicProgress) -> None:
        """Put one progress item, conditional on the plan belonging to the learner."""
        partition_key = f"PLAN#{plan_id}"
        transaction = [
            {
                "ConditionCheck": {
                    "TableName": self._table.name,
                    "Key": {"PK": partition_key, "SK": "META"},
                    "ConditionExpression": "learner_id = :learner",
                    "ExpressionAttributeValues": {":learner": learner_id},
                }
            },
            {
                "Put": {
                    "TableName": self._table.name,
                    "Item": {
                        "PK": partition_key,
                        "SK": f"PROGRESS#{progress.topic_id}",
                        "entity_type": "PROGRESS",
                        "topic_id": progress.topic_id,
                        "status": progress.status,
                        "updated_at": progress.updated_at,
                    },
                }
            },
        ]
        try:
            self._table.meta.client.transact_write_items(TransactItems=transaction)
        except ClientError as error:
            if error.response["Error"]["Code"] == "TransactionCanceledException":
                raise PlanNotFoundError(plan_id) from error
            raise


def repository_factory(env: Mapping[str, str]) -> Callable[[], DynamoDBPlanRepository]:
    """Validate DATA_BACKEND now and return a function that connects on first use."""
    make_table = table_factory(env)
    return lambda: DynamoDBPlanRepository(make_table())


def table_factory(env: Mapping[str, str]) -> Callable[[], Any]:
    """Validate DATA_BACKEND now and return a function that opens the table on first use.

    local: DynamoDB Local with dummy credentials (development and tests).
    aws:   the real table, using the standard AWS credential chain (for example an assumed role
           selected with AWS_PROFILE). Never dummy keys.
    """
    backend = env.get("DATA_BACKEND", "local").strip()
    table_name = env.get("DYNAMODB_TABLE_NAME", "study-planner")
    if backend == "local":

        def local() -> Any:
            resource = boto3.resource(
                "dynamodb",
                endpoint_url=env.get("DYNAMODB_ENDPOINT_URL", "http://localhost:8001"),
                region_name="us-east-1",
                aws_access_key_id="local",
                aws_secret_access_key="local",
            )
            return resource.Table(table_name)

        return local
    if backend == "aws":

        def aws() -> Any:
            resource = boto3.resource(
                "dynamodb", region_name=env.get("DYNAMODB_REGION", "us-east-2")
            )
            return resource.Table(table_name)

        return aws
    raise RepositoryConfigurationError(f"DATA_BACKEND must be local or aws; got '{backend}'")


def _activity_item(partition_key: str, activity: PlanActivity) -> dict[str, Any]:
    item: dict[str, Any] = {
        "PK": partition_key,
        "SK": f"ACTIVITY#{activity.sequence:04d}",
        "entity_type": "ACTIVITY",
        "sequence": activity.sequence,
        "topic_id": activity.topic_id,
    }
    if activity.explanation is not None:
        item["explanation"] = activity.explanation
        item["suggested_minutes"] = activity.suggested_minutes
    if activity.citations:
        item["citations"] = [dict(citation.__dict__) for citation in activity.citations]
    return item


def _generation(item: dict[str, Any] | None) -> GenerationMetadata | None:
    """Rebuild generation metadata; plans created before Slice 2 have none."""
    if item is None:
        return None
    return GenerationMetadata(
        source=item["source"],
        provider=item["provider"],
        model_id=item["model_id"],
        prompt_version=item["prompt_version"],
        latency_ms=_as_int(item["latency_ms"]),
        input_tokens=_optional_int(item.get("input_tokens")),
        output_tokens=_optional_int(item.get("output_tokens")),
        fallback_reason=item.get("fallback_reason"),
        searches=_optional_int(item.get("searches")),
        model_turns=_optional_int(item.get("model_turns")),
    )


def _learner_key(learner_id: str) -> str:
    return f"LEARNER#{learner_id}"


def _encode_cursor(key: Mapping[str, Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(dict(key), sort_keys=True).encode()).decode()


def _decode_cursor(cursor: str, partition: str) -> dict[str, str]:
    """Accept only a well-formed index key for this learner's own partition."""
    try:
        key = json.loads(base64.urlsafe_b64decode(cursor.encode()))
    except (binascii.Error, ValueError) as error:
        raise InvalidCursorError("cursor is not valid") from error
    if (
        not isinstance(key, dict)
        or set(key) != _CURSOR_KEYS
        or not all(isinstance(value, str) for value in key.values())
        or key["GSI1PK"] != partition
    ):
        raise InvalidCursorError("cursor is not valid")
    return key


def _optional_int(value: int | Decimal | None) -> int | None:
    return None if value is None else int(value)


def _as_int(value: int | Decimal) -> int:
    """Normalize DynamoDB numeric values for the domain model."""
    return int(value)
