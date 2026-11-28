# Slice 7b brief: CI on every pull request, CD to `dev` through OIDC

- **Status:** approved by the owner (2026-11-27), with D1 to D10 from `learning-brief.md`.
- **Documents:** `learning-brief.md` and `acceptance-criteria.md` (drafts); `test-plan.md`,
  `implementation-evidence.md` and `learning-debrief.md` follow approval.

## Problem and user

- **User:** the owner, as the only developer and the release approver.
- **The problem:**
  - every gate runs by hand on the laptop;
  - deploys use the owner's own AWS session;
  - GitHub holds none of the work since the first commit.

  Nothing stops an unchecked change from reaching `dev`, and Slice 8's `prod` needs a reviewed
  path.
- **Outcome:** every pull request is checked by CI at no cost. Every merge to `main` deploys to
  `dev` after one approval, through short-lived OIDC credentials, and is proven by
  `deploy-check`.

## Journey

- **Starts** when the owner pushes a branch and opens a pull request.
- **Ends** when the `dev` deployment of the merged commit is green, `deploy-check` included.
- **Failure:**
  - a failed gate blocks the merge;
  - a denied assume, a policy violation or a failed apply stops the deploy with a red job;
  - a failed `deploy-check` leaves the previous artifacts in S3 for a fix-forward.

## Scope

**In scope:**
- publishing the history after a secret scan of every commit;
- a new public repo **`ci-templates`**, tagged `v1.0.0`:
  - reusable workflows `python.yml`, `node.yml` (npm), `terraform-check.yml`,
    `terraform-plan.yml`, `terraform-deploy.yml` and `security.yml`;
  - setup composite actions;
  - sample projects and a `self-test.yml` that runs every template on them, including one
    sample that must fail;
  - `infra/aws-account` (the account's GitHub OIDC provider) and the module
    `modules/github-oidc-roles`;
- this repo's workflows, calling `ci-templates` at a pinned SHA: `ci.yml` (pull requests and
  `main`), `deploy-dev.yml` (after CI on `main`), `cloud-evals.yml` (by hand);
- `infra/bootstrap` calls the module for the `ci-plan` and `ci-deploy` roles;
- optional third-party key variables in the baseline (D7);
- the `dev` environment, its secrets, the ruleset on `main`, Dependabot for actions;
- least-privilege probes for both CI roles, including denied assumes.

**Out of scope:**
- `java.yml` (Maven), `docker.yml` (ECR, Trivy), and the `job_workflow_ref` trust pin (Slice 7c);
- `prod`, promotion, release tags, rollback, the hosted UI and `static-site-deploy.yml`
  (Slice 8);
- pipeline alerts and dashboards (6d);
- Gradle, pnpm, yarn, self-hosted runners, artifact signing.

## Where the data lives and moves

```mermaid
flowchart LR
    DEV["Owner's branch"] -->|"1. push, pull request"| CI["CI jobs, no AWS"]
    DEV -->|"2. pull request"| PLAN["plan job"]
    PLAN -->|"3. OIDC token to STS, ci-plan role"| STATE["S3 Terraform state"]
    CI -->|"4. ci-ok green, merge"| APPROVE{"5. owner approves dev"}
    APPROVE -->|"6. OIDC token to STS, ci-deploy role"| DEPLOY["deploy job"]
    DEPLOY -->|"7. plan, policy check, apply"| AWS["dev: Lambda, Runtime, table, KB, Gateway"]
    DEPLOY -->|"8. deploy-check, signed"| AWS
    DEPLOY -.->|"lock and state"| STATE
```

| Who | Action | GitHub event | What it does |
| --- | --- | --- | --- |
| Owner | push and open a pull request | `pull_request` | CI jobs, plan summary comment, `ci-ok` |
| Owner | merge | `push` to `main` | CI on `main`, plan, a pending `dev` deployment |
| Owner | approve `dev` | environment review | package, plan, policy, apply, wait, `deploy-check` |
| Owner | run cloud evals | `workflow_dispatch` | `run-evals.sh --target cloud`, report in the job summary |

## Data ownership and persistence

- **No new application data.** Terraform state stays in the existing S3 bucket with native
  locking. The pipeline reads and writes it only through `ci-deploy`, and reads it through
  `ci-plan`.
- **GitHub holds:** the code, public workflow logs (summaries only), and environment secrets
  (role ARNs, state bucket, `budget_email`, the study-log repository owner and name).
- **GitHub does not hold:** AWS keys, the GitHub study-log token, the YouTube key, plan files.

## Risks

1. **Something sensitive in an old commit** becomes public when pushed: gitleaks over the whole
   history first, and the owner reviews any finding before the push.
2. **The deploy role is broad by necessity** (it manages IAM roles): explicit deny on its own
   roles, the approval gate, and the least-privilege probes in `deploy-check`.
3. **Public logs leak details:** summaries only, secrets masked, no plan artifacts.
4. **CI differs from local:** CI calls the same scripts and commands as `verify-slice-07.sh`.
5. **A template change breaks callers:** callers pin a SHA, `ci-templates` tests every template
   on its samples before a tag, and Dependabot proposes upgrades as pull requests that run CI.
6. **Templates too specific to this repo:** every repo-specific step is an input or stays in
   this repo, and the samples are not this project.
7. **Flaky e2e** (the next-activity race noted in 6a) blocks merges: measured on the first
   runs; fixed in the test, never retried silently.
