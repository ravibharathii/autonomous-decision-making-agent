"""DynamoDB implementation of authoritative plan persistence."""

import base64
import binascii
import json
import os
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from study_planner_api.domain import (
    AwsUpdate,
    Citation,
    ConstraintChange,
    FocusMetadata,
    GeneratedCurriculum,
    GenerationMetadata,
    PlanActivity,
    PlanPage,
    PlanSummary,
    PlanTopic,
    PlanVersionSummary,
    ResourcePick,
    StudyPlan,
    Topic,
    TopicMinutesChange,
    TopicProgress,
    TopicResources,
    WhatChanged,
)
from study_planner_api.repository import (
    PLANS_PAGE_SIZE,
    InvalidCursorError,
    PlanAlreadyExistsError,
    PlanNotFoundError,
    VersionConflictError,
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
        if plan.model_id is not None:
            metadata["model_id"] = plan.model_id
        if plan.curriculum is not None:
            metadata["curriculum"] = _curriculum_item(plan.curriculum)
        _snapshot(metadata, plan)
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

    def _partition(self, plan_id: str) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
        """One strongly consistent Query of the plan's item collection (all versions)."""
        response = self._table.query(
            KeyConditionExpression=Key("PK").eq(f"PLAN#{plan_id}"),
            ConsistentRead=True,
        )
        items = response.get("Items", [])
        return next((item for item in items if item["SK"] == "META"), None), items

    def get(self, plan_id: str) -> StudyPlan | None:
        """Read the plan partition and reconstruct its latest version."""
        metadata, items = self._partition(plan_id)
        if metadata is None:
            return None
        latest = _latest(metadata)
        return _version(metadata, items, latest, latest)

    def get_version(self, plan_id: str, version: int) -> StudyPlan | None:
        """Reconstruct one version exactly as it was stored, with today's progress."""
        metadata, items = self._partition(plan_id)
        if metadata is None or not 1 <= version <= _latest(metadata):
            return None
        return _version(metadata, items, version, _latest(metadata))

    def list_versions(self, plan_id: str) -> tuple[PlanVersionSummary, ...] | None:
        """Summaries of every version, oldest first."""
        metadata, items = self._partition(plan_id)
        if metadata is None:
            return None
        sources = [metadata] + sorted(
            (item for item in items if item["entity_type"] == "VERSION"),
            key=lambda item: item["version"],
        )
        return tuple(
            PlanVersionSummary(
                version=_as_int(source["version"]),
                created_at=source.get("created_at"),
                reason=source.get("reason"),
                weekly_minutes=_as_int(source["weekly_minutes"]),
                target_weeks=_as_int(source["target_weeks"]),
                goal=source["goal"],
            )
            for source in sources
        )

    def create_version(self, plan: StudyPlan, expected_version: int) -> None:
        """Put the version and its activities and move META.latest_version, all or nothing.

        The pointer moves only if it still equals expected_version (optimistic concurrency) and
        the plan belongs to the learner; version 1 plans have no pointer yet.
        """
        partition_key = f"PLAN#{plan.plan_id}"
        prefix = _version_key(plan.version)
        version_item: dict[str, Any] = {
            "PK": partition_key,
            "SK": prefix,
            "entity_type": "VERSION",
            "version": plan.version,
            "correlation_id": plan.correlation_id,
            "goal": plan.goal,
            "weekly_minutes": plan.weekly_minutes,
            "target_weeks": plan.target_weeks,
            "created_at": plan.created_at,
        }
        if plan.reason is not None:
            version_item["reason"] = plan.reason
        if plan.generation is not None:
            version_item["generation"] = dict(plan.generation.__dict__)
        if plan.what_changed is not None:
            version_item["what_changed"] = _what_changed_item(plan.what_changed)
        _snapshot(version_item, plan)
        pointer = "latest_version = :expected"
        if expected_version == 1:
            pointer = f"(attribute_not_exists(latest_version) OR {pointer})"
        transaction: list[dict[str, Any]] = [
            {
                "Update": {
                    "TableName": self._table.name,
                    "Key": {"PK": partition_key, "SK": "META"},
                    "UpdateExpression": "SET latest_version = :version",
                    "ConditionExpression": f"learner_id = :learner AND {pointer}",
                    "ExpressionAttributeValues": {
                        ":version": plan.version,
                        ":expected": expected_version,
                        ":learner": plan.learner_id,
                    },
                }
            },
            {
                "Put": {
                    "TableName": self._table.name,
                    "Item": version_item,
                    "ConditionExpression": "attribute_not_exists(PK)",
                }
            },
        ]
        transaction.extend(
            {
                "Put": {
                    "TableName": self._table.name,
                    "Item": _activity_item(
                        partition_key, activity, f"{prefix}#", "VERSION_ACTIVITY"
                    ),
                }
            }
            for activity in plan.activities
        )
        try:
            self._table.meta.client.transact_write_items(TransactItems=transaction)
        except ClientError as error:
            if error.response["Error"]["Code"] == "TransactionCanceledException":
                raise VersionConflictError(plan.plan_id) from error
            raise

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

    def put_resources(self, plan_id: str, learner_id: str, resources: TopicResources) -> None:
        """Slice 5f: put one topic's resources, conditional on the plan belonging to the learner.
        One item per topic (RESOURCES#<topic_id>), shared by every version of the plan."""
        partition_key = f"PLAN#{plan_id}"
        item = dict(resources.__dict__)
        item.update(
            PK=partition_key,
            SK=f"RESOURCES#{resources.topic_id}",
            entity_type="RESOURCES",
            picks=[dict(pick.__dict__) for pick in resources.picks],
            missing=list(resources.missing),
        )
        transaction = [
            {
                "ConditionCheck": {
                    "TableName": self._table.name,
                    "Key": {"PK": partition_key, "SK": "META"},
                    "ConditionExpression": "learner_id = :learner",
                    "ExpressionAttributeValues": {":learner": learner_id},
                }
            },
            {"Put": {"TableName": self._table.name, "Item": item}},
        ]
        try:
            self._table.meta.client.transact_write_items(TransactItems=transaction)
        except ClientError as error:
            if error.response["Error"]["Code"] == "TransactionCanceledException":
                raise PlanNotFoundError(plan_id) from error
            raise


class DynamoDBQuota:
    """Slice 5f: the daily YouTube search count (QUOTA#youtube, one item per UTC day), taken
    with a conditional update so concurrent requests never pass the limit."""

    def __init__(
        self,
        table: Any,
        limit: int,
        today: Callable[[], str] = lambda: datetime.now(UTC).date().isoformat(),
    ) -> None:
        self._table = table
        self._limit = limit
        self._today = today

    def take(self) -> bool:
        try:
            self._table.update_item(
                Key={"PK": "QUOTA#youtube", "SK": self._today()},
                UpdateExpression="ADD searches :one",
                ConditionExpression="attribute_not_exists(searches) OR searches < :limit",
                ExpressionAttributeValues={":one": 1, ":limit": self._limit},
            )
        except ClientError as error:
            if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False
            raise
        return True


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


def _activity_item(
    partition_key: str, activity: PlanActivity, prefix: str = "", entity_type: str = "ACTIVITY"
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "PK": partition_key,
        "SK": f"{prefix}ACTIVITY#{activity.sequence:04d}",
        "entity_type": entity_type,
        "sequence": activity.sequence,
        "topic_id": activity.topic_id,
    }
    if activity.explanation is not None:
        item["explanation"] = activity.explanation
        item["suggested_minutes"] = activity.suggested_minutes
    if activity.citations:
        item["citations"] = [dict(citation.__dict__) for citation in activity.citations]
    if activity.updates:
        item["updates"] = [dict(update.__dict__) for update in activity.updates]
    return item


def _version_key(version: int) -> str:
    return f"V#{version:04d}"


def _latest(metadata: dict[str, Any]) -> int:
    return _as_int(metadata.get("latest_version", 1))


def _version(
    metadata: dict[str, Any], items: list[dict[str, Any]], version: int, latest: int
) -> StudyPlan:
    """Version 1 lives in META and ACTIVITY# items; later versions in V#000n items."""
    if version == 1:
        source = metadata
        activity_items = [item for item in items if item["entity_type"] == "ACTIVITY"]
    else:
        prefix = _version_key(version)
        source = next(item for item in items if item["SK"] == prefix)
        activity_items = [item for item in items if item["SK"].startswith(f"{prefix}#ACTIVITY#")]
    return StudyPlan(
        plan_id=metadata["plan_id"],
        correlation_id=source["correlation_id"],
        version=_as_int(source["version"]),
        status=metadata["status"],
        subject_id=metadata["subject_id"],
        goal=source["goal"],
        weekly_minutes=_as_int(source["weekly_minutes"]),
        target_weeks=_as_int(source["target_weeks"]),
        activities=tuple(
            PlanActivity(
                sequence=_as_int(item["sequence"]),
                topic_id=item["topic_id"],
                explanation=item.get("explanation"),
                suggested_minutes=_optional_int(item.get("suggested_minutes")),
                citations=tuple(Citation(**cited) for cited in item.get("citations", [])),
                updates=tuple(AwsUpdate(**update) for update in item.get("updates", [])),
            )
            for item in sorted(activity_items, key=lambda item: item["sequence"])
        ),
        generation=_generation(source.get("generation")),
        learner_id=metadata.get("learner_id"),
        created_at=source.get("created_at"),
        progress=tuple(
            TopicProgress(item["topic_id"], item["status"], item["updated_at"])
            for item in items
            if item["entity_type"] == "PROGRESS"
        ),
        reason=source.get("reason"),
        what_changed=_what_changed(source.get("what_changed")),
        latest_version=latest,
        model_id=metadata.get("model_id"),
        topics=tuple(
            PlanTopic(t["topic_id"], t["title"], tuple(t["prerequisites"]))
            for t in source.get("topics", [])
        ),
        focus=_focus(source.get("focus")),
        curriculum=_curriculum(metadata.get("curriculum")),
        resources=tuple(
            _resources(item) for item in items if item.get("entity_type") == "RESOURCES"
        ),
    )


def _what_changed_item(what: WhatChanged) -> dict[str, Any]:
    return {
        "constraints": [dict(change.__dict__) for change in what.constraints],
        "topics": [dict(change.__dict__) for change in what.topics],
        "frozen_topics": list(what.frozen_topics),
        "topics_added": list(what.topics_added),
        "topics_removed": list(what.topics_removed),
    }


def _snapshot(item: dict[str, Any], plan: StudyPlan) -> None:
    """Slice 5d: the version's own topics and how its focus was picked."""
    if plan.topics:
        item["topics"] = [
            {"topic_id": t.topic_id, "title": t.title, "prerequisites": list(t.prerequisites)}
            for t in plan.topics
        ]
    if plan.focus is not None:
        item["focus"] = dict(plan.focus.__dict__)


def _curriculum_item(curriculum: GeneratedCurriculum) -> dict[str, Any]:
    """Slice 5e: the whole generated curriculum, once per plan, in META."""
    item = dict(curriculum.__dict__)
    item["source"] = "generated"
    item["topics"] = [
        {"topic_id": t.topic_id, "title": t.title, "prerequisites": list(t.prerequisites)}
        for t in curriculum.topics
    ]
    return item


def _curriculum(item: dict[str, Any] | None) -> GeneratedCurriculum | None:
    if item is None:
        return None
    return GeneratedCurriculum(
        subject_name=item["subject_name"],
        topics=tuple(
            Topic(t["topic_id"], tuple(t["prerequisites"]), t["title"]) for t in item["topics"]
        ),
        generator_model=item["generator_model"],
        provider=item["provider"],
        method=item["method"],
        attempts=_as_int(item["attempts"]),
        latency_ms=_as_int(item["latency_ms"]),
        input_tokens=_optional_int(item.get("input_tokens")),
        output_tokens=_optional_int(item.get("output_tokens")),
        cost_micro_usd=_optional_int(item.get("cost_micro_usd")),
        price_as_of=item.get("price_as_of"),
    )


def _resources(item: dict[str, Any]) -> TopicResources:
    return TopicResources(
        topic_id=item["topic_id"],
        picks=tuple(ResourcePick(**pick) for pick in item.get("picks", [])),
        source=item["source"],
        method=item["method"],
        provider=item["provider"],
        model_id=item["model_id"],
        found_at=item["found_at"],
        missing=tuple(item.get("missing", [])),
        videos=item.get("videos", "ok"),
        fallback_reason=item.get("fallback_reason"),
        input_tokens=_optional_int(item.get("input_tokens")),
        output_tokens=_optional_int(item.get("output_tokens")),
        cost_micro_usd=_optional_int(item.get("cost_micro_usd")),
        price_as_of=item.get("price_as_of"),
    )


def _focus(item: dict[str, Any] | None) -> FocusMetadata | None:
    if item is None:
        return None
    return FocusMetadata(
        topic_id=item["topic_id"],
        reason=item["reason"],
        source=item["source"],
        method=item["method"],
        provider=item["provider"],
        model_id=item["model_id"],
        latency_ms=_as_int(item["latency_ms"]),
        fallback_reason=item.get("fallback_reason"),
        input_tokens=_optional_int(item.get("input_tokens")),
        output_tokens=_optional_int(item.get("output_tokens")),
    )


def _what_changed(item: dict[str, Any] | None) -> WhatChanged | None:
    if item is None:
        return None
    return WhatChanged(
        constraints=tuple(ConstraintChange(**change) for change in item["constraints"]),
        topics=tuple(
            TopicMinutesChange(
                change["topic_id"],
                _optional_int(change["before"]),
                _optional_int(change["after"]),
            )
            for change in item["topics"]
        ),
        frozen_topics=tuple(item["frozen_topics"]),
        topics_added=tuple(item.get("topics_added", [])),
        topics_removed=tuple(item.get("topics_removed", [])),
    )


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
        cost_micro_usd=_optional_int(item.get("cost_micro_usd")),
        price_as_of=item.get("price_as_of"),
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
