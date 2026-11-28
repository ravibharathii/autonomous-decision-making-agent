"""Slice 7b: the CI/CD workflow keeps its safety rules (AC-02, AC-05, AC-06, AC-07)."""

import re
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[3]
WORKFLOWS = ROOT / ".github" / "workflows"
TEMPLATES = "ravibharathii/ci-templates/.github/workflows/"


def _load(name: str) -> dict[str, Any]:
    # PyYAML reads the key `on` as True (YAML 1.1); keep it as "on".
    text = (WORKFLOWS / name).read_text()
    data: dict[Any, Any] = yaml.safe_load(text)
    if True in data:
        data["on"] = data.pop(True)
    return data


CI = _load("ci.yml")
JOBS: dict[str, Any] = CI["jobs"]


def test_every_workflow_starts_with_no_permissions() -> None:
    for path in WORKFLOWS.glob("*.yml"):
        assert _load(path.name)["permissions"] == {}, path.name


def test_no_workflow_runs_fork_code_with_repository_rights() -> None:
    for path in WORKFLOWS.glob("*.yml"):
        assert "pull_request_target" not in _load(path.name)["on"], path.name


def test_every_action_and_template_is_pinned_to_a_commit() -> None:
    uses = re.findall(r"^\s*(?:-\s+)?uses:\s*(\S+)", (WORKFLOWS / "ci.yml").read_text(), re.M)
    assert uses
    for ref in uses:
        assert re.search(r"@[0-9a-f]{40}$", ref), ref


def test_ci_ok_waits_for_every_check_but_not_the_deploy() -> None:
    checks = {name for name in JOBS if name not in {"ci-ok", "deploy-dev"}}
    assert set(JOBS["ci-ok"]["needs"]) == checks
    assert JOBS["ci-ok"]["if"] == "always()"


def test_the_plan_runs_only_on_pull_requests_from_this_repository() -> None:
    plan = JOBS["plan"]
    assert plan["uses"].startswith(TEMPLATES + "terraform-plan.yml@")
    assert "github.event_name == 'pull_request'" in plan["if"]
    assert "head.repo.full_name == github.repository" in plan["if"]
    assert "dependabot[bot]" in plan["if"]
    assert plan["permissions"] == {
        "contents": "read",
        "id-token": "write",
        "pull-requests": "write",
    }
    assert plan["secrets"]["role-to-assume"] == "${{ secrets.AWS_PLAN_ROLE_ARN }}"


def test_dev_is_deployed_only_from_main_after_every_check() -> None:
    deploy = JOBS["deploy-dev"]
    assert deploy["uses"].startswith(TEMPLATES + "terraform-deploy.yml@")
    assert deploy["needs"] == "ci-ok"
    assert deploy["if"] == "github.event_name == 'push' && github.ref == 'refs/heads/main'"
    assert deploy["with"]["environment"] == "dev"
    assert deploy["permissions"] == {"contents": "read", "id-token": "write"}
    assert deploy["secrets"]["role-to-assume"] == "${{ secrets.AWS_DEPLOY_ROLE_ARN }}"


def test_a_deploy_is_never_cancelled_by_a_newer_push() -> None:
    assert CI["concurrency"]["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"


def test_both_aws_jobs_enforce_the_ci_policy_on_the_plan() -> None:
    for name in ("plan", "deploy-dev"):
        command = JOBS[name]["with"]["policy-command"]
        assert "study_planner_infra.allowlist --ci" in command, name
        assert '"$PLAN_JSON"' in command, name


def test_the_deploy_checks_the_live_system_after_applying() -> None:
    post = JOBS["deploy-dev"]["with"]["post-command"]
    for script in ("wait-for-runtime.sh", "set-span-retention.sh", "deploy-check.sh"):
        assert f"./scripts/{script}" in post


def test_no_credential_reaches_github() -> None:
    text = (WORKFLOWS / "ci.yml").read_text()
    assert "GITHUB_TOKEN" not in text
    assert "YOUTUBE" not in text
    assert "aws-access-key-id" not in text


def test_the_ci_roles_module_is_validated_too() -> None:
    assert "infra/ci" in JOBS["infra"]["with"]["directories"].split()
