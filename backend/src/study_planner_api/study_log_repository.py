"""DynamoDB storage for study logs (Slice 5b), in the plan's own partition.

    PLAN#<plan_id>  LOG#<log_id>              the log: status, exact text, issue
    PLAN#<plan_id>  LOG#<log_id>#EVENT#<nnn>  append-only audit events

Every write is one TransactWriteItems: the log's status condition and the events'
attribute_not_exists together mean two requests can never both move a log, and an event, once
written, is never replaced.
"""

from decimal import Decimal
from typing import Any

from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from study_planner_api.repository import PlanNotFoundError
from study_planner_api.study_log_service import LogEvent, StudyLog, TransitionConflictError

LOG_PREFIX = "LOG#"
_MUTABLE = ("status", "sending_at", "issue_number", "issue_url", "failure_reason", "retryable")


def _log_key(log: StudyLog) -> dict[str, str]:
    return {"PK": f"PLAN#{log.plan_id}", "SK": f"{LOG_PREFIX}{log.log_id}"}


def _log_item(log: StudyLog) -> dict[str, Any]:
    fields = {name: value for name, value in log.__dict__.items() if name != "events"}
    return {**_log_key(log), "entity_type": "STUDY_LOG", **fields}


def _event_item(log: StudyLog, event: LogEvent) -> dict[str, Any]:
    return {
        "PK": f"PLAN#{log.plan_id}",
        "SK": f"{LOG_PREFIX}{log.log_id}#EVENT#{event.sequence:03d}",
        "entity_type": "STUDY_LOG_EVENT",
        **event.__dict__,
    }


def _number(value: int | Decimal | None) -> int | None:
    return None if value is None else int(value)


def _event(item: dict[str, Any]) -> LogEvent:
    return LogEvent(
        sequence=int(item["sequence"]),
        type=item["type"],
        at=item["at"],
        actor=item["actor"],
        content_sha256=item["content_sha256"],
        github_status=_number(item.get("github_status")),
        issue_number=_number(item.get("issue_number")),
        reason=item.get("reason"),
    )


def _log(item: dict[str, Any], events: list[LogEvent]) -> StudyLog:
    fields: dict[str, Any] = {
        name: item.get(name) for name in StudyLog.__dataclass_fields__ if name != "events"
    }
    fields["issue_number"] = _number(fields["issue_number"])
    fields["retryable"] = bool(fields["retryable"])
    return StudyLog(**fields, events=tuple(sorted(events, key=lambda e: e.sequence)))


class DynamoDBStudyLogRepository:
    """Study logs in the plans table."""

    def __init__(self, table: Any) -> None:
        self._table = table

    def _put(self, item: dict[str, Any]) -> dict[str, Any]:
        return {
            "Put": {
                "TableName": self._table.name,
                "Item": item,
                "ConditionExpression": "attribute_not_exists(SK)",
            }
        }

    def _write(self, transaction: list[dict[str, Any]], conflict: Exception) -> None:
        try:
            self._table.meta.client.transact_write_items(TransactItems=transaction)
        except ClientError as error:
            if error.response["Error"]["Code"] == "TransactionCanceledException":
                raise conflict from error
            raise

    def create(self, log: StudyLog) -> None:
        owner_check = {
            "ConditionCheck": {
                "TableName": self._table.name,
                "Key": {"PK": f"PLAN#{log.plan_id}", "SK": "META"},
                "ConditionExpression": "learner_id = :learner",
                "ExpressionAttributeValues": {":learner": log.learner_id},
            }
        }
        transaction = [owner_check, self._put(_log_item(log))]
        transaction += [self._put(_event_item(log, event)) for event in log.events]
        self._write(transaction, PlanNotFoundError(log.plan_id))

    def _items(self, plan_id: str, prefix: str) -> list[dict[str, Any]]:
        query: dict[str, Any] = {
            "KeyConditionExpression": Key("PK").eq(f"PLAN#{plan_id}")
            & Key("SK").begins_with(prefix),
            "ConsistentRead": True,
        }
        items: list[dict[str, Any]] = []
        while True:
            response = self._table.query(**query)
            items += response.get("Items", [])
            if "LastEvaluatedKey" not in response:
                return items
            query["ExclusiveStartKey"] = response["LastEvaluatedKey"]

    def _logs(self, items: list[dict[str, Any]]) -> list[StudyLog]:
        events: dict[str, list[LogEvent]] = {}
        for item in items:
            if item["entity_type"] == "STUDY_LOG_EVENT":
                log_id = item["SK"][len(LOG_PREFIX) :].split("#EVENT#")[0]
                events.setdefault(log_id, []).append(_event(item))
        return [
            _log(item, events.get(item["log_id"], []))
            for item in items
            if item["entity_type"] == "STUDY_LOG"
        ]

    def get(self, plan_id: str, log_id: str) -> StudyLog | None:
        logs = self._logs(self._items(plan_id, f"{LOG_PREFIX}{log_id}"))
        return next((log for log in logs if log.log_id == log_id), None)

    def list(self, plan_id: str) -> list[StudyLog]:
        logs = self._logs(self._items(plan_id, LOG_PREFIX))
        return sorted(logs, key=lambda log: (log.created_at, log.log_id), reverse=True)

    def transition(
        self, log: StudyLog, expected: frozenset[str], events: tuple[LogEvent, ...]
    ) -> StudyLog:
        allowed = {f":expected{index}": status for index, status in enumerate(sorted(expected))}
        update = {
            "Update": {
                "TableName": self._table.name,
                "Key": _log_key(log),
                "UpdateExpression": "SET " + ", ".join(f"#{name} = :{name}" for name in _MUTABLE),
                "ConditionExpression": f"#status IN ({', '.join(allowed)})",
                "ExpressionAttributeNames": {f"#{name}": name for name in _MUTABLE},
                "ExpressionAttributeValues": {
                    **{f":{name}": getattr(log, name) for name in _MUTABLE},
                    **allowed,
                },
            }
        }
        transaction = [update] + [self._put(_event_item(log, event)) for event in events]
        self._write(transaction, TransitionConflictError(log.log_id))
        return StudyLog(**{**log.__dict__, "events": log.events + events})
