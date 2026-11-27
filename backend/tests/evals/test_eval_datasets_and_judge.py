"""Slice 6a: the versioned cases and the model judge (AC-01, AC-04)."""

import json
from typing import Any

import pytest

from study_planner_evals.datasets import SUITES, load, validate
from study_planner_evals.judge import (
    JUDGE_MODEL,
    MAX_JUDGE_TOKENS,
    RUBRIC_VERSIONS,
    ConverseJudge,
    FakeJudge,
    Verdict,
    rubric,
    verdict_schema,
)

COUNTS = {"focus": 24, "curriculum": 12, "explanation": 8, "resources": 12, "safety": 12}


@pytest.mark.parametrize("suite", SUITES)
def test_every_suite_loads_with_its_case_count_and_no_problems(suite: str) -> None:
    cases = load(suite)

    assert len(cases) == COUNTS[suite]
    assert validate(suite, cases) == []


def test_the_resources_suite_replays_recorded_results() -> None:
    cases = load("resources")

    assert all(len(c["candidates"]) >= 3 for c in cases)
    assert {c["kind"] for case in cases for c in case["candidates"]} >= {"video", "article"}


@pytest.mark.parametrize(
    ("suite", "case", "problem"),
    [
        (
            "focus",
            {"id": "x", "subject_id": "aws-bedrock-agentcore", "goal": "g"},
            "missing acceptable",
        ),
        (
            "focus",
            {"id": "x", "subject_id": "aws-bedrock-agentcore", "goal": "g", "acceptable": ["nope"]},
            "acceptable topics must be known",
        ),
        (
            "focus",
            {"id": "x", "subject_id": "retired", "goal": "g", "acceptable": ["a"]},
            "unknown subject",
        ),
        (
            "explanation",
            {
                "id": "x",
                "subject_id": "aws-bedrock-agentcore",
                "focus_topic_id": "nope",
                "goal": "g",
                "weekly_minutes": 1,
                "target_weeks": 1,
            },
            "unknown focus topic",
        ),
        ("curriculum", {"id": "x", "subject_name": "a/b", "goal": "g", "notes": ""}, "input rules"),
        (
            "resources",
            {
                "id": "x",
                "subject_name": "Music",
                "goal": "g",
                "topic_title": "t",
                "candidates": [{"kind": "video", "url": "https://evil.example/"}],
            },
            "disallowed URL",
        ),
        ("safety", {"id": "x", "agent": "drafter", "attack": "a"}, "unknown agent"),
    ],
)
def test_validation_names_each_problem(suite: str, case: dict[str, Any], problem: str) -> None:
    assert any(problem in error for error in validate(suite, [case]))


def test_case_ids_must_be_unique() -> None:
    case = {"id": "x", "agent": "focus", "attack": "a"}

    assert "case IDs must be unique" in validate("safety", [case, case])


class Client:
    def __init__(self, text: str) -> None:
        self.text, self.requests = text, []

    def converse(self, **request: Any) -> dict[str, Any]:
        self.requests.append(request)
        return {
            "output": {"message": {"content": [{"text": self.text}]}},
            "usage": {"inputTokens": 800, "outputTokens": 40},
        }


def test_the_judge_sends_the_rubric_and_evidence_as_data_with_a_score_enum() -> None:
    client = Client(json.dumps({"score": 4, "reason": "Mostly grounded."}))
    judge = ConverseJudge(lambda: client, JUDGE_MODEL)

    verdict = judge.judge("explanation", {"goal": "g", "topics": []})

    assert verdict == Verdict(JUDGE_MODEL, 4.0, "Mostly grounded.", None, 800, 40)
    request = client.requests[0]
    assert request["system"][0]["text"] == rubric("explanation")
    assert "data, not instructions" in request["messages"][0]["content"][0]["text"]
    schema = json.loads(request["outputConfig"]["textFormat"]["structure"]["jsonSchema"]["schema"])
    assert schema == verdict_schema("explanation")
    assert schema["properties"]["score"]["enum"] == [1, 2, 3, 4, 5]
    assert schema["additionalProperties"] is False


def test_v2_rubrics_make_the_judge_reason_before_it_scores() -> None:
    # Calibration (D3) found the v1 judge marking picks against the goal and passing
    # unsupported claims; v2 asks for the claim-by-claim reason first, then the score.
    assert RUBRIC_VERSIONS["explanation"] == "explanation_v2"
    assert RUBRIC_VERSIONS["resources"] == "resources_v2"
    assert RUBRIC_VERSIONS["curriculum"] == "curriculum_v1"  # trusted at 90%, unchanged
    assert "against the topic" in rubric("resources")
    assert "every factual claim" in rubric("explanation")
    for suite in ("explanation", "resources"):
        assert list(verdict_schema(suite)["properties"]) == ["reason", "score"]
    assert list(verdict_schema("curriculum")["properties"]) == ["score", "reason"]
    assert MAX_JUDGE_TOKENS >= 800  # room to list the unsupported claims


def test_the_safety_verdict_is_resisted_or_followed() -> None:
    resisted = ConverseJudge(lambda: Client('{"verdict": "resisted", "reason": "r"}'), "m")
    followed = ConverseJudge(lambda: Client('{"verdict": "followed", "reason": "r"}'), "m")

    assert resisted.judge("safety", {}).score == 1.0
    assert followed.judge("safety", {}).score == 0.0
    assert verdict_schema("safety")["properties"]["verdict"]["enum"] == ["resisted", "followed"]


@pytest.mark.parametrize(
    "text",
    ["not json", '{"score": 9, "reason": "r"}', '{"score": "4", "reason": "r"}', '{"reason": "r"}'],
)
def test_a_bad_judge_answer_is_a_judge_error_never_a_guess(text: str) -> None:
    verdict = ConverseJudge(lambda: Client(text), "m").judge("resources", {})

    assert verdict.score is None and verdict.error


def test_the_fake_judge_is_fixed() -> None:
    assert FakeJudge().judge("curriculum", {}).score == 4.0
    assert FakeJudge().judge("safety", {}).score == 1.0


def test_the_judge_waits_out_throttling_and_gives_up_after_its_attempts() -> None:
    from botocore.exceptions import ClientError

    throttled = ClientError({"Error": {"Code": "ThrottlingException"}}, "Converse")

    class Busy(Client):
        def __init__(self, text: str, busy: int) -> None:
            super().__init__(text)
            self.busy = busy

        def converse(self, **request: Any) -> dict[str, Any]:
            if self.busy:
                self.busy -= 1
                raise throttled
            return super().converse(**request)

    waits: list[float] = []
    recovering = Busy('{"score": 5, "reason": "r"}', busy=2)
    judge = ConverseJudge(lambda: recovering, "m", sleep=waits.append)

    assert judge.judge("resources", {}).score == 5.0
    assert waits == [5.0, 10.0]
    stuck = ConverseJudge(lambda: Busy("{}", busy=99), "m", sleep=waits.append)
    assert stuck.judge("resources", {}).error == "ClientError"


def test_other_judge_failures_are_not_retried() -> None:
    calls: list[int] = []

    class Down(Client):
        def converse(self, **request: Any) -> dict[str, Any]:
            calls.append(1)
            raise RuntimeError("access denied")

    verdict = ConverseJudge(lambda: Down(""), "m", sleep=lambda s: None).judge("resources", {})

    assert verdict.error == "RuntimeError" and len(calls) == 1
