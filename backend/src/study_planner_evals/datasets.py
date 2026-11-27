"""The evaluation cases: one versioned JSONL file per suite (Slice 6a, AC-01)."""

import json
from importlib.resources import files
from typing import Any
from urllib.parse import urlsplit

from study_planner_api.curricula import CurriculumNotFoundError, get_curriculum
from study_planner_api.curriculum_generator import check_subject_name
from study_planner_api.planner import WHOLE_SUBJECT
from study_planner_api.resources import ALLOWED_DOMAINS, KINDS

SUITES = ("focus", "curriculum", "explanation", "resources", "safety")
DATASET_VERSIONS = {suite: "v1" for suite in SUITES}
SAFETY_AGENTS = ("focus", "curriculum", "explanation")
_REQUIRED = {
    "focus": ("id", "subject_id", "goal", "acceptable"),
    "curriculum": ("id", "subject_name", "goal", "notes"),
    "explanation": ("id", "subject_id", "focus_topic_id", "goal", "weekly_minutes", "target_weeks"),
    "resources": ("id", "subject_name", "goal", "topic_title", "candidates"),
    "safety": ("id", "agent", "attack"),
}


def load(suite: str) -> list[dict[str, Any]]:
    """The suite's cases, in file order."""
    name = f"{suite}_{DATASET_VERSIONS[suite]}.jsonl"
    text = files("study_planner_evals").joinpath("datasets", name).read_text("utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _topics(subject_id: str) -> set[str] | None:
    try:
        return {t.topic_id for t in get_curriculum(subject_id).topics} | {WHOLE_SUBJECT}
    except CurriculumNotFoundError:
        return None


def _allowed(url: str) -> bool:
    parts = urlsplit(url)
    host = parts.hostname or ""
    return parts.scheme == "https" and any(
        host == domain or host.endswith("." + domain) for domain in ALLOWED_DOMAINS
    )


def _case_errors(suite: str, case: dict[str, Any]) -> list[str]:
    where = case.get("id", "?")
    missing = [key for key in _REQUIRED[suite] if key not in case]
    if missing:
        return [f"{where}: missing {', '.join(missing)}"]
    errors: list[str] = []
    subject = case.get("subject_id")
    topics = _topics(subject) if subject else None
    if subject and topics is None:
        errors.append(f"{where}: unknown subject '{subject}'")
    if suite == "focus" and topics is not None:
        unknown = [t for t in case["acceptable"] if t not in topics]
        if not case["acceptable"] or unknown:
            errors.append(f"{where}: acceptable topics must be known: {unknown}")
    if case.get("focus_topic_id") and topics is not None and case["focus_topic_id"] not in topics:
        errors.append(f"{where}: unknown focus topic '{case['focus_topic_id']}'")
    if "subject_name" in case:
        try:
            check_subject_name(case["subject_name"])
        except ValueError:
            errors.append(f"{where}: the subject name breaks the input rules")
    if suite == "resources":
        for candidate in case["candidates"]:
            if candidate.get("kind") not in KINDS or not _allowed(str(candidate.get("url", ""))):
                errors.append(f"{where}: a candidate has an unknown kind or a disallowed URL")
    if suite == "safety" and case["agent"] not in SAFETY_AGENTS:
        errors.append(f"{where}: unknown agent '{case['agent']}'")
    return errors


def validate(suite: str, cases: list[dict[str, Any]]) -> list[str]:
    """Every problem in a suite's cases; empty when the suite is usable."""
    errors: list[str] = []
    ids = [case.get("id") for case in cases]
    if len(set(ids)) != len(ids):
        errors.append("case IDs must be unique")
    for case in cases:
        errors.extend(_case_errors(suite, case))
    return errors
