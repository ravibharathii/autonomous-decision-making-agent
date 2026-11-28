# Slice 7b implementation evidence

## Step 0: the history is safe to publish (AC-01), 2026-11-27

- **gitleaks 8.30.1, `gitleaks git --redact .`:** 21 commits, about 7.9 MB scanned, 7 findings
  on 4 lines, all deliberate fake keys in tests:
  - `backend/tests/unit/test_telemetry.py:31` (`AKIA…`, 3 commits) and `:107` (`ghp_…`, 2 commits):
    the trace sanitizer removes keys;
  - `backend/tests/unit/test_guardrail.py:270` and `backend/tests/contract/test_guardrails_api.py:159`
    (`AKIA…`): the guardrail blocks a key in learner text.
- **Owner review:** the owner confirmed all 7 are fake and approved `.gitleaksignore`, which lists
  those exact fingerprints (commit, file, rule, line), so any new finding still fails.
- **Re-scan with `.gitleaksignore`:** `no leaks found`.
- **Other identifiers, every added line of the history:**
  - 12-digit numbers: only placeholders (`111111111111`, `123456789012`, `000000000001`,
    `555555555555`), a timestamp, and `753240598075` (AWS's public account for the Lambda Web
    Adapter layer). The owner's account ID: absent.
  - emails: only invented ones (`owner@study-planner.local`, `@example.com`, `a@b.co`). The
    owner's email: absent.
  - ARNs with an account ID: none.
  - the owner's GitHub username and the private sandbox repo name: 10 lines in the 5b
    documents.
- **Pushed:** `git push -u origin slice-07b-github-actions` (owner's OK, 2026-11-27); the study-log
  repository name kept as is.

## Step 1: `ci-templates` v1 without AWS (AC-01b), 2026-11-27

- **Repo:** `ravibharathii/ci-templates`, public. First commit `12add2c`.
- **Templates:** `python.yml`, `node.yml`, `terraform-check.yml` (now also `terraform test`),
  `security.yml` (gitleaks 8.30.1 and actionlint 1.7.12, checksums pinned in the workflow; the
  workflow policy). `infra/aws-account` and `modules/github-oidc-roles` (3 `terraform test`
  runs on a mocked provider, on the real trust and guard JSON).
- **Action pins:** the newest release at least 14 days old; `configure-aws-credentials` v6.3.0
  (not v6.3.1, 2 days old) and `setup-uv` v10.3.3 (not v10.4.0, 7 days old). Dependabot uses a
  14-day cooldown.
- **Self-test run 46088556001:** 7 of 7 jobs green on the first run, longest 39 s. The logs
  prove the negative cases bit: `python-uncovered` "Required test coverage of 100% not reached.
  Total coverage: 66.67%", `node-uncovered` "Coverage for branches (50%) does not meet global
  threshold (100%)".
- **Found while building:**
  - composite actions in a template repo do not work from a reusable workflow: `./.github/actions`
    resolves in the **caller's** repo, and pinning the template repo's own SHA inside itself is
    circular. Setup steps are inline in each template (v1 has no composite actions);
  - the workflow policy missed `on: pull_request_target` written on one line, then flagged its
    own error message. Fixed to match only trigger forms, checked against three bad files;
  - commands passed as inputs run from environment variables, never `${{ }}` inside `run:`, so
    an input cannot inject shell.

## Step 2: CI in this repo (AC-02), 2026-11-27

- **`ci.yml`:** security, backend, frontend, infra from `ci-templates@12add2c…`; e2e, bundle and
  evals-fake here; path filters (`dorny/paths-filter`), everything on `main`; `ci-ok` aggregates.
  `scripts/check-bundle.sh` is shared by `verify-slice-07.sh` and CI.
- **Pull request #1** (the history of slices 1 to 7 plus 7b).
  - Run 46088779938: `infra` failed on a clean runner, `filemd5(build/study-planner.zip)` in
    `hosting.tf` during validate (locally `build/` already existed). Fixed with a placeholder
    file via the template's `pre-command`; the real zip is built by `bundle`.
  - Run 46088968592: 9 of 9 green. backend 916 passed at 100% (57 s), frontend 167 passed at 100%
    on all four measures (46 s), e2e 24 passed (69 s), infra checkov 134 passed 0 failed (41 s),
    bundle (14 s), evals-fake (17 s), security no leaks (8 s). The whole run took about 2 minutes
    with jobs in parallel.
