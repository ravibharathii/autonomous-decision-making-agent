# Slice 7b test plan

Workflows are tested at three levels: static checks on the YAML (fast, local, in pytest), the
`ci-templates` self-test against sample projects, and real runs on GitHub and AWS recorded as
evidence. No step mocks GitHub or AWS at the acceptance boundary.

## 0. Before anything is pushed (AC-01)

1. `gitleaks git` over every commit; each finding reviewed by the owner.
2. A search of every added line for 12-digit account IDs, emails and ARNs with an account.
3. The owner's OK, then `git push -u origin slice-07b-github-actions`.

## 1. Static checks, local and in CI (AC-09)

A pytest module, `backend/tests/unit/test_workflows.py`, reads the YAML with PyYAML (already in
`uv.lock` through a dependency; added to the dev group explicitly, with `types-PyYAML`) and
checks every file in `.github/workflows/`:
- every `uses:` of an action or reusable workflow ends in a 40-character SHA;
- the top-level `permissions` is `{}`;
- no `pull_request_target` trigger;
- jobs that ask for `id-token: write` name an `environment` or run only on `pull_request` and
  `main`, matching the trust policies;
- the deploy job has a `concurrency` group with `cancel-in-progress: false`.

`actionlint` runs on every workflow (in `ci-templates` and here), locally and in CI.

## 2. `ci-templates` self-test (AC-01b)

- `examples/python` (uv, one function, 100% coverage) and `examples/python-uncovered` (an
  untested branch). The self-test asserts the first job passes and the second fails, through a
  final job that reads `needs.*.result`.
- `examples/node` (npm, Vitest, 100% coverage) and the same failing twin.
- `examples/terraform` (a `null_resource`-free module that only validates) for
  `terraform-check.yml`.
- `security.yml` on the repo itself.
- `terraform-plan.yml` and `terraform-deploy.yml` are proven by this repo's real runs (section 4),
  not by a sample, since they need AWS.

## 3. Terraform (AC-03, AC-04, AC-07)

- `infra/aws-account` and `modules/github-oidc-roles`: `terraform validate`, checkov, and a
  `terraform test` file for the module asserting the trust conditions (`aud`, exact `sub`
  values) and the explicit deny statements.
- This repo's `infra/bootstrap`: the existing infra checks, plus the plan reviewed by the owner
  before apply.
- AC-07: `make cloud-plan` with no `.env.github` and `.env.youtube` shows no change to the two
  credential providers; a local plan with a bumped version shows the key update.

## 4. Real runs, recorded as evidence

| Proof | AC |
| --- | --- |
| First pull request (the history and the workflows) green, with `ci-ok` | AC-01, AC-02 |
| A throwaway pull request that drops coverage: `ci-ok` red, merge blocked | AC-02, AC-09 |
| A docs-only pull request: heavy jobs skipped, `ci-ok` green | AC-02 |
| Plan comment on an `infra/` pull request: addresses and actions only | AC-05 |
| Merge, approval, deploy job, `deploy-check` 13/13 | AC-06 |
| Two merges close together: the second waits | AC-06 |
| A plan that adds a banned resource stops before apply (in a throwaway branch, run to the policy step and not merged) | AC-06 |
| Least-privilege probes: the new CI-role block passes, and an assume from a non-matching `sub` is denied | AC-03, AC-04 |
| A direct push to `main` is rejected | AC-09 |
| Cloud evals run by hand, scorecard in the job summary | AC-08 |
| CloudTrail `AssumeRoleWithWebIdentity` events with the session name | AC-10 |

## 5. Local gates unchanged

`./scripts/verify-slice-07b.sh` runs `verify-slice-07.sh`, the workflow tests, and `actionlint`.
