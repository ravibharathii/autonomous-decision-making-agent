# Slice 7b acceptance criteria (approved by the owner, 2026-11-27)

The items marked *(D#)* are the proposed defaults in `learning-brief.md` section 11.

## AC-01: The history is published safely *(D2)*

- **Given** the local history of slices 1 to 7,
- **when** gitleaks scans every commit,
- **then** it reports no secret (or each finding is reviewed by the owner and removed before the
  push), and the history is pushed on `slice-07b-github-actions` and merged to `main` by a pull
  request whose CI is green.

## AC-01b: `ci-templates` v1 is shared, tested and versioned *(D1)*

- **Given** the public repo `ci-templates`,
- **when** a pull request changes a template,
- **then** `self-test.yml` runs `python.yml`, `node.yml` (npm), `terraform-check.yml` and
  `security.yml` against the sample projects, and a sample with a deliberate coverage drop must
  fail its job (the self-test asserts the failure).
- **And** `v1.0.0` is tagged from a green `main`, holds no account ID, role ARN or secret, and
  this repo calls every shared workflow at that tag's commit SHA.
- **And** a new repo needs only a caller file with inputs (shown by the Python and Node samples'
  own caller files in `examples/`).

## AC-02: CI checks every pull request at no cost *(D3)*

- **Given** a pull request from a branch of this repo,
- **when** CI runs,
- **then** `backend`, `frontend`, `e2e`, `infra`, `bundle` and `evals-fake` run the same
  commands as `verify-slice-07.sh` (except the Langfuse check), with no AWS credentials, and
  `ci-ok` passes only if all of them passed or were skipped by path filters.
- **And** a pull request that breaks one gate (proved with a deliberate coverage drop) turns
  `ci-ok` red and cannot be merged.
- **And** a docs-only pull request skips the heavy jobs and `ci-ok` is green.

## AC-03: AWS access only through OIDC *(D4)*

- The account's GitHub OIDC provider is created by `ci-templates/infra/aws-account`, and the
  roles `study-planner-ci-plan` and `study-planner-ci-deploy` by this repo's `infra/bootstrap`
  through `ci-templates/modules/github-oidc-roles` (pinned); both applied only by the owner.
- `ci-plan` trusts only `aud = sts.amazonaws.com` and `sub` of this repo's pull requests and
  `main`. `ci-deploy` trusts only `sub = repo:<owner>/<repo>:environment:dev`.
- No AWS access key exists in GitHub secrets or in any IAM user for CI.

## AC-04: The CI roles are least privilege *(D5)*

- `ci-plan` can read the state and describe the managed resources, and is denied any write
  (state included).
- `ci-deploy` can manage `study-planner*` resources, and is denied changes to the two CI roles,
  their policies and the OIDC provider, and anything outside the project's resources.
- The least-privilege probes gain a block per CI role (IAM policy simulator), and a denied
  assume is shown for a trust that does not match.

## AC-05: The plan summary on a pull request *(D6)*

- **Given** a pull request that changes `infra/`,
- **when** the plan job runs with `ci-plan`,
- **then** the pull request gets one comment (updated on each push) listing resource addresses
  and actions only, with no attribute values, and no plan file is uploaded.
- **And** a pull request from a fork gets no plan and no AWS access.

## AC-06: Deploy to `dev` after approval *(D6)*

- **Given** a merge to `main` with CI green,
- **when** the owner approves the `dev` environment,
- **then** one job packages the bundle, plans, runs the pay-per-use policy check, applies that
  plan, waits for the runtime, and runs `deploy-check` (13/13).
- **And** a second merge while a deploy runs waits; it never cancels the running apply.
- **And** a policy violation stops the job before apply, and a failed `deploy-check` turns the
  job red.

## AC-07: Third-party keys stay out of GitHub *(D7)*

- `plan` and `apply` succeed without the GitHub token or YouTube key and change nothing about
  either credential.
- Rotation still works locally: `make cloud-apply` with the `.env.*` files and a bumped
  `*_version` updates the key.

## AC-08: Cloud evaluation by hand *(D8)*

- A `workflow_dispatch` workflow runs `run-evals.sh --target cloud` with a chosen model through
  `ci-deploy` in the `dev` environment and writes the scorecard to the job summary. It has no
  schedule.

## AC-09: Supply chain and `main` protection *(D9, D10)*

- Every `uses:` is pinned to a 40-character commit SHA (checked by a test), every workflow sets
  `permissions: {}` at the top, and no workflow uses `pull_request_target`.
- Dependabot opens weekly pull requests for GitHub Actions.
- The ruleset on `main` requires a pull request and `ci-ok`, and blocks force pushes and
  deletion: a direct push to `main` is rejected.

## AC-10: Evidence and cost

- `implementation-evidence.md` records the run links, job durations (cold and cached), the
  CloudTrail events of one assume, and the AWS spend of the slice (expected about $1.25).
