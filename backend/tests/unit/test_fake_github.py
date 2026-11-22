"""Slice 5b: the in-process fake GitHub answers like the Gateway's OpenAPI target (AC-10)."""

import pytest

from study_planner_api.fake_github import FakeGitHub

CREATE = {"title": "Week 1", "body": "Done.\n\nstudy-log-id: abc", "labels": ["study-log"]}


def test_issues_are_numbered_and_listed_newest_first() -> None:
    github = FakeGitHub("local/study-log-sandbox")

    first = github.run("create_study_log_issue", CREATE)
    github.run("create_study_log_issue", CREATE | {"title": "Week 2"})
    found = github.run("find_study_log_issues", {"labels": "study-log", "per_page": 1})

    assert first["number"] == 1
    assert first["html_url"] == "https://example.invalid/local/study-log-sandbox/issues/1"
    assert first["labels"] == [{"name": "study-log"}]
    assert [issue["number"] for issue in found["items"]] == [2]
    assert len(github.run("find_study_log_issues", {})["items"]) == 2


@pytest.mark.parametrize(
    "arguments",
    [
        CREATE | {"title": ""},
        CREATE | {"title": "x" * 81},
        CREATE | {"labels": ["bug"]},
        {"title": "t", "body": "b"},
    ],
)
def test_input_the_gateway_would_reject_is_a_validation_error(
    arguments: dict[str, object],
) -> None:
    github = FakeGitHub("local/r")

    result = github.run("create_study_log_issue", arguments)

    assert result["error"].startswith("ValidationException")
    assert github.issues == []


@pytest.mark.parametrize("status", [401, 403, 404, 422, 429, 500])
def test_github_failures_look_like_the_gateway_s_debug_errors(status: int) -> None:
    github = FakeGitHub("local/r")
    github.fail = str(status)

    result = github.run("create_study_log_issue", CREATE)

    assert result["error"].startswith(f"Client error: API request failed with status: {status}")
    assert github.issues == []


def test_timeouts_before_and_after_the_write() -> None:
    github = FakeGitHub("local/r")
    github.fail = "timeout_before"
    with pytest.raises(TimeoutError):
        github.run("create_study_log_issue", CREATE)
    assert github.issues == []

    github.fail = "timeout_after"
    with pytest.raises(TimeoutError):
        github.run("create_study_log_issue", CREATE)
    assert len(github.issues) == 1
    assert github.fail is None  # one-shot, so the retry can find the issue


def test_an_unknown_tool_is_an_error() -> None:
    assert "error" in FakeGitHub("local/r").run("delete_repo", {})
