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

## Step 3: OIDC and the CI roles (AC-03, AC-04, AC-07), 2026-11-27

- **Owner review, then apply** of the reviewed plan files:
  - `ci-templates/infra/aws-account`: 1 added, the GitHub OIDC provider (no thumbprint).
  - `infra/ci`: 6 added, `study-planner-ci-plan` and `study-planner-ci-deploy`, each with a
    permissions policy and the module's guard policy. A re-plan of both: no changes.
- **Trust, read back from IAM:** `aud = sts.amazonaws.com` on both; `sub` exactly
  `repo:<owner>/autonomous-decision-making-agent:pull_request` or `:ref:refs/heads/main` (plan),
  `:environment:dev` (deploy).
- **IAM Access Analyzer:** no errors; its one suggestion (`s3:DeleteBucket` already covered by
  `s3:DeleteBucket*`) applied. Deploy policies: 7,948 of 10,240 characters.
- **Deviation:** the roles live in `infra/ci` with S3 state (key `ci/terraform.tfstate`), not in
  `infra/bootstrap`, whose state is local. Applied only from the owner's machine (`make ci-roles`).
- **Limits recorded:** AgentCore, guardrail, Knowledge Base and credential provider rights are
  scoped to the account and region (AWS-generated IDs), not by name; the deploy role can edit the
  project's app roles, so the `dev` approval and the `main` ruleset are the control.
- **D7 implemented as placeholder plus guard:** the provider requires a key attribute, so a
  missing key becomes `"not-sent: ..."`; `allowlist --ci` fails any non-no-op change to a
  credential provider. Local proof: a plan with no keys shows both providers as no-op and passes.
- **Defect found by the real plan:** the bundle's multipart ETag never equals its MD5, so every
  plan re-uploaded it and redeployed the Lambda and the Runtime. Fixed with `source_hash`; one
  last update of the three on the next deploy.

## Step 4: GitHub `dev`, plan and deploy templates, 2026-11-27

- **Environment `dev`:** required reviewer the owner (self-review allowed: one owner), deployment
  branches `main` only. Secret `AWS_DEPLOY_ROLE_ARN` in `dev`; repository secrets
  `AWS_PLAN_ROLE_ARN`, `TF_BACKEND_HCL`, `TFVARS` (budget email, study-log repo; no key, checked
  before upload).
- **ci-templates `dcd36bd`:** `terraform-plan.yml` (`-lock=false`, summary of addresses and
  actions only, PR comment updated in place, plan files deleted) and `terraform-deploy.yml`
  (environment, never-cancelled concurrency, plan, policy, apply that plan with progress lines
  only, post-command). actionlint clean.
- **This repo:** `plan` on its own pull requests (not forks or Dependabot, which have no
  secrets); `deploy-dev` after `ci-ok` on `main`, post-command wait-for-runtime,
  set-span-retention, deploy-check. `test_workflows.py`: 11 tests; five mutations of `ci.yml`
  (deploy without ci-ok, Dependabot plan, no `--ci`, write-all, no `infra/ci`) each failed one.
  Backend 937 passed, 100%.
- **Not added:** `types-pyyaml` (released 5 days earlier; mypy does not check the tests).
- **First PR plan (run 46109645956) failed:** `Not authorized to perform
  sts:AssumeRoleWithWebIdentity`. The repository has immutable subjects
  (`use_immutable_subject: true`), so `sub` is `repo:<owner>@<id>/<repo>@<id>:...`. Fixed by a
  `subject_prefix` input on the module (ci-templates `b3d1699`, 2 new tests, red then green; a
  prefix naming another repository is rejected) and the immutable prefix in `infra/ci`. Owner
  approved; applied 0 added, 2 changed (trust subjects only); re-plan no changes.
- **Second PR plan (run 46110344367) was wrong:** 14 changes, including `create
  aws_s3_bucket.documents` and delete-then-create of its public access block, policy, encryption,
  versioning and lifecycle. Cause: HeadBucket needs `s3:ListBucket`, which the CI roles had only
  on the state and artifacts buckets; the provider read the 403 as a deleted bucket. Not merged,
  nothing applied; the three buckets checked live: all four public access blocks on, policies not
  public, SSE on. The account-level public access block is not set (offered separately).
- **Fixes, owner approved:** `BucketsExist` (`s3:ListBucket` on `study-planner-*`) on both roles,
  applied 0 added, 2 changed, re-plan clean. `allowlist --ci` now also fails any delete or
  replace of PROTECTED types (buckets and their policy, public access block, encryption and
  versioning, the table, vector bucket and index, Knowledge Base, memory): 30 new cases, red then
  green; 120 infra tests pass.
