"""An in-process GitHub for --fake and --local (Slice 5b, D8): no token, no network, $0.

It answers in the shapes measured through the Gateway's OpenAPI target in the spike: the issue
object, a list of issues, input checks as a ValidationException, and GitHub failures as the
DEBUG-level "Client error: API request failed with status: NNN - ..." text.
"""

import json
from typing import Any

from study_planner_api.tool_errors import tool_error

LABEL = "study-log"
TITLE_LIMIT = 80
FAILURES = ("401", "403", "404", "422", "429", "500", "timeout_before", "timeout_after")
MESSAGES = {
    "401": "Bad credentials",
    "403": "Resource not accessible by personal access token",
    "404": "Not Found",
    "422": "Validation Failed",
    "429": "API rate limit exceeded",
    "500": "Server Error",
}


class FakeGitHub:
    """Numbered issues in memory, newest first. Set `fail` to one of FAILURES for the next
    create; it is one-shot, so a retry sees a healthy GitHub."""

    def __init__(self, repository: str) -> None:
        self.repository = repository
        self.issues: list[dict[str, Any]] = []
        self.fail: str | None = None

    def run(self, tool: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if tool == "create_study_log_issue":
            return self._create(arguments)
        if tool == "find_study_log_issues":
            limit = int(arguments.get("per_page", 30))
            return {"items": list(reversed(self.issues))[:limit]}
        return {"error": f"Unknown tool '{tool}'"}

    def _create(self, arguments: dict[str, Any]) -> dict[str, Any]:
        title, body, labels = (arguments.get(k) for k in ("title", "body", "labels"))
        if (
            not isinstance(title, str)
            or not 1 <= len(title) <= TITLE_LIMIT
            or not isinstance(body, str)
            or labels != [LABEL]
        ):
            return tool_error("ValidationException - Parameter validation failed")
        failure, self.fail = self.fail, None
        if failure == "timeout_before":
            raise TimeoutError("GitHub did not answer")
        if failure in MESSAGES:
            detail = json.dumps({"message": MESSAGES[failure], "status": failure})
            return tool_error(f"Client error: API request failed with status: {failure} - {detail}")
        number = len(self.issues) + 1
        issue = {
            "number": number,
            "html_url": f"https://example.invalid/{self.repository}/issues/{number}",
            "title": title,
            "body": body,
            "labels": [{"name": LABEL}],
            "user": {"login": "fake-owner"},
        }
        self.issues.append(issue)
        if failure == "timeout_after":
            raise TimeoutError("GitHub created the issue, but the answer was lost")
        return dict(issue)
