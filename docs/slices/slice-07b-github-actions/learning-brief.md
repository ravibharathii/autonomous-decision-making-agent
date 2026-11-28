# Slice 7b learning brief: CI on every pull request, CD to `dev` through OIDC

- **Status:** approved by the owner on 2026-11-27, D1 to D10 (D1 as decided, D2 to D10 at their defaults), and the creation of the public `ci-templates` repo.
- **Order (owner decision, 2026-11-27):** 7 (API and agents hosted), then **7b** (GitHub
  Actions), then 8 (hosted UI, Cognito, `prod`, release and rollback), then 6c and 6d.
- **Shared CI/CD (owner decisions, 2026-11-27):**
  - the pipeline will serve other repos (Python with uv, Node.js with npm, Java with Maven,
    Docker, Terraform on AWS, mostly the same account), so the jobs live in a new public repo,
    **`ci-templates`**, versioned by tag, and this repo is its first caller;
  - **7b** builds `ci-templates` v1 with what this repo uses (python, node, terraform check,
    plan and deploy, security), the account-level OIDC setup, and this repo's CI/CD;
  - **7c** (new) adds `java.yml` (Maven) and `docker.yml` (ECR with a lifecycle rule), with
    sample projects, and pins the deploy trust to the shared workflow (`job_workflow_ref`);
  - **8** adds `static-site-deploy.yml` with the hosted UI (S3 and CloudFront, a static Next.js
    export), plus Cognito, `prod`, release and rollback.
- **Why now:** `make deploy` works, but only from your laptop, using your own AWS session, with
  the gates run by hand. Slice 8 adds `prod`, and a release to `prod` should come from a
  reviewed pipeline, not a laptop. 7b builds that pipeline against `dev` first.
- **Builds on:** the verify scripts (every slice), the Terraform baseline and pay-per-use policy
  check (3a, ADR 0002), least privilege (3a to 7), the bundle and `make deploy-check` (7), and
  the fake evaluation (6a).

## 0. What I found before writing this

| Fact | Why it matters |
| --- | --- |
| GitHub `main` holds only the first commit. Slices 1 to 7 (19 commits) exist only on your machine, on the local branch `slice-03a-aws-baseline-observability`. | CI cannot run code GitHub has never seen. The first step of 7b is to publish the history. |
| The repository is **public**. | Standard runners are free with no minute limit, and rulesets and environment reviewers are free. But **workflow logs and artifacts are public too**, which shapes D2, D6 and D7. |
| No 12-digit account ID or email is in the committed tree. The state bucket name (with the account ID), `terraform.tfvars` and the `.env.*` keys are git-ignored. | Publishing looks safe. A secret scanner over **every commit** (not just the tree) confirms it before the push (D2). |
| `plan` and `apply` need the GitHub token and YouTube key today (ephemeral variables with no default). | CI would need both third-party keys. D7 removes that need. |
| The local gates include a Langfuse trace check that starts the full Langfuse stack in Docker. | It is heavy for CI. D3 keeps it local. |

## 1. What you will be able to do at the end

- **Open a pull request and see one green check** (`ci-ok`) that means: backend and frontend at
  100% coverage, lint, types, audit, build, browser tests on DynamoDB Local, Terraform checks,
  the bundle, and the fake evaluation all passed. No AWS calls, no cost.
- **See the Terraform plan of a pull request** as a summary of resource changes, made with a
  read-only AWS role that GitHub gets **without any stored AWS key**.
- **Merge to `main`, approve once, and watch `dev` deploy:** plan, the pay-per-use policy
  check, apply, wait for the runtime, then `deploy-check` against the hosted API.
- **Run the cloud evaluation by hand** from the Actions tab when you want a new scorecard.
- **Start a new repo's CI in minutes:** a short `ci.yml` that calls `ci-templates@v1` with a
  few settings.
- **Explain the main ideas:**
  - reusable workflows (`workflow_call`): inputs, secrets, outputs, versioning by tag, and how a
    template repo tests itself;
  - OpenID Connect (OIDC) federation and `AssumeRoleWithWebIdentity`: how a GitHub job proves
    who it is to AWS;
  - trust-policy conditions on the token's claims (`aud`, `sub`), and why the `sub` claim is the
    security boundary;
  - why CI must never be able to change its own permissions;
  - GitHub environments as an approval gate, rulesets on `main`, least-privilege
    `GITHUB_TOKEN` permissions, and pinning actions by commit SHA;
  - where to see a pipeline's AWS calls in CloudTrail.

## 2. Features and concepts

### OIDC federation: AWS access with no stored keys *(D4)*

The old way stores an IAM user's access key as a GitHub secret. That key never expires, and if it
leaks it works from anywhere. With OIDC there is no key to leak.

```mermaid
sequenceDiagram
    autonumber
    participant J as GitHub job
    participant T as GitHub OIDC token service
    participant S as AWS STS
    participant I as IAM role trust policy
    participant A as AWS APIs

    J->>T: request an ID token, audience sts.amazonaws.com
    T-->>J: signed JWT with claims repo, ref, environment, sub
    J->>S: AssumeRoleWithWebIdentity, role ARN and the JWT
    S->>S: check the signature against the registered GitHub provider
    S->>I: do aud and sub match the conditions
    alt claims match
        I-->>S: allowed
        S-->>J: temporary credentials, 1 hour
        J->>A: terraform plan or apply
    else a fork, another repo, another branch or environment
        I-->>S: denied
        S-->>J: AccessDenied, the job stops
    end
```

- **AWS side, all in Terraform:** one IAM **OIDC identity provider** for
  `token.actions.githubusercontent.com` (account-wide, free), and roles whose **trust policy**
  allows `sts:AssumeRoleWithWebIdentity` only when the token's claims match.
- **The `sub` claim** names where the job runs. Examples for this repo:
  - `repo:<owner>/<repo>:pull_request` for a pull request job;
  - `repo:<owner>/<repo>:environment:dev` for a job that uses the `dev` environment.

  Matching `sub` exactly is what stops another repository, a fork or a branch job from taking
  the role. A trust policy that checks only `aud` would let **any** GitHub repository in.
- **GitHub side:** the job asks for `permissions: id-token: write`, and the official
  `aws-actions/configure-aws-credentials` action does the exchange.
- **Fork pull requests** get no OIDC token and no secrets from GitHub, so a stranger's pull
  request can run CI but never reach AWS.

### Two CI roles, and who creates them *(D4, D5)*

| Role | Trusted for | Can do |
| --- | --- | --- |
| `study-planner-ci-plan` | `sub` = `…:pull_request` and `…:ref:refs/heads/main` | Read-only: describe and list the resources Terraform manages, read the state object. Plan runs with `-lock=false`, so it never writes. |
| `study-planner-ci-deploy` | `sub` = `…:environment:dev` only | Create and change the `study-planner*` resources the baseline manages, read and write the state. **Explicitly denied** any change to the two CI roles and the OIDC provider. |

- **Who creates what:** the pipeline uses these roles but can never edit them. If CI could edit
  its own role, any workflow change merged to `main` could grant itself more. So both are
  applied only by you, from your laptop:
  - **the OIDC provider** exists once per AWS account, and other repos will share it. It lives
    in `ci-templates/infra/aws-account/`, with its own state in the existing state bucket
    (`account/terraform.tfstate`);
  - **each repo's CI roles** come from a Terraform module, `ci-templates/modules/github-oidc-roles`
    (repo name, environments, the policies). This repo calls it from `infra/bootstrap`, pinned
    to a tag.
- **The honest limit (D5):** Terraform manages IAM roles (the app, API, agents and admin roles),
  so the deploy role must be able to change `study-planner-*` roles. A malicious change merged
  to `main` could widen those roles. The guards are your approval before every deploy, the
  ruleset on `main`, and `deploy-check` running the least-privilege probes after every apply.

### The shared template repo, `ci-templates` *(D1)*

| In `ci-templates` v1 (7b) | Added later | Stays in this repo |
| --- | --- | --- |
| `python.yml`: uv, ruff, mypy, pytest with a coverage threshold | `java.yml`: Maven, JaCoCo threshold, dependency check (7c) | `e2e` on DynamoDB Local |
| `node.yml`: npm audit, lint, typecheck, tests with coverage, build | `docker.yml`: BuildKit cache, Trivy scan, push to ECR through OIDC (7c) | `bundle` and its content check |
| `terraform-check.yml`: fmt, validate, checkov | `static-site-deploy.yml`: S3 release folder, CloudFront switch, smoke check (8) | `evals-fake` and cloud evals |
| `terraform-plan.yml`: plan through OIDC, summary comment, no plan file | | `deploy-check` |
| `terraform-deploy.yml`: approval gate, plan, policy hook, apply | | the pay-per-use policy script |
| `security.yml`: gitleaks over every commit, the SHA-pin check | | the path filters |
| composite actions `setup-python-uv`, `setup-node-npm`, `setup-terraform` | | |
| `modules/github-oidc-roles` and `infra/aws-account` | | |

- **A caller looks like this** (shortened):

  ```yaml
  jobs:
    backend:
      uses: <owner>/ci-templates/.github/workflows/python.yml@<sha of v1.0.0>
      with: { working-directory: backend, python-version: "3.13", coverage: 100 }
  ```

  Callers pin a commit SHA and Dependabot proposes the next tag, so a template change never
  reaches a repo unasked.
- **The policy hook:** `terraform-deploy.yml` takes an optional command run on the plan JSON
  before apply. This repo passes its pay-per-use check (ADR 0002); other repos may pass their
  own or none.
- **Testing the templates:** `ci-templates` holds tiny sample projects (`examples/python`,
  `examples/node`, `examples/terraform`) and a `self-test.yml` that runs every template against
  them on each pull request, including one sample that must fail (a coverage drop) to prove the
  gate bites. A tag is cut only from a green `main`.
- **Public:** `ci-templates` is public, so any of your repos can call it with no access
  settings. It holds no secrets, account IDs or role ARNs: those are inputs.

### CI: the gates you run by hand today, as jobs *(D3)*

| Job | Runs | Needs |
| --- | --- | --- |
| `backend` | `python.yml`: ruff, mypy, pytest with 100% coverage | uv, Python 3.13, DynamoDB Local |
| `frontend` | `node.yml`: npm audit, lint, typecheck, vitest with 100% coverage, build | Node 22 |
| `e2e` | the 24 Playwright tests in Chromium against the real API (fake models) and DynamoDB Local | both, plus Docker |
| `infra` | `terraform fmt`, `validate`, checkov, the pay-per-use policy unit tests | Terraform 1.15, checkov |
| `bundle` | `package.sh` and the bundle content check | uv |
| `evals-fake` | `run-evals.sh --fake` | uv |
| `ci-ok` | passes only if every job above passed or was skipped | nothing |

- **Path filters:** a first `changes` job decides what ran; a docs-only pull request skips the
  heavy jobs. `ci-ok` is the one required check, so skipped jobs never block a merge.
- **Caching:** uv, npm and the Playwright browser are cached by lock-file hash.
- **`verify-slice-07.sh` stays the local truth.** CI runs the same commands, not a second
  definition of "green". The Langfuse trace check stays local (D3).

### CD: from merge to a checked `dev` *(D6)*

```mermaid
flowchart LR
    M["1. merge to main"] --> C["2. CI on main"]
    C --> P["3. plan job, ci-plan role, summary in the log"]
    P --> G{"4. owner approves the dev environment"}
    G -->|"approved"| D["5. deploy job, ci-deploy role"]
    G -->|"rejected or 30 days"| X["nothing changes"]
    D --> D1["package, plan, policy check, apply that plan"]
    D1 --> D2["wait for the runtime"]
    D2 --> D3["6. deploy-check against the hosted API"]
    D3 -->|"fail"| F["job red, previous artifacts still in S3"]
```

- **Why the deploy job plans again:** a saved plan file holds sensitive values in plain text
  (for example `budget_email`), and artifacts on a public repository can be downloaded by anyone
  signed in to GitHub. So the deploy job plans, checks and applies inside one job, after your
  approval. The plan you approved and the plan applied are of the same commit. If the state
  changed in between, the deploy job's summary shows it.
- **One deploy at a time:** a `concurrency` group on `dev`, never cancelled midway (a cancelled
  apply can leave a stale lock).
- **Logs are public**, so jobs print change summaries (addresses and actions), never resource
  attributes, and the account ID and role ARNs come from secrets that GitHub masks.

### GitHub controls *(D9, D10)*

- **Environment `dev`:** you as the required reviewer, deployments only from `main`. The deploy
  role trusts only this environment's `sub`, so the AWS side enforces the same rule.
- **Ruleset on `main`:** pull request required, `ci-ok` must pass, no force push or deletion.
  No review required (a single owner cannot approve their own pull request).
- **`permissions: {}` by default** in every workflow; each job asks only for what it needs
  (`contents: read`, `id-token: write` for AWS jobs, `pull-requests: write` only to comment the
  plan summary).
- **Actions pinned to a full commit SHA**, not a tag (a tag can be moved to malicious code), with
  Dependabot proposing updates weekly.

## 3. Data flow

```mermaid
flowchart LR
    subgraph Dev["Your machine"]
        BR["slice branch"]
        BS["by hand: account OIDC provider, this repo's CI roles"]
    end

    subgraph TPL["GitHub, ci-templates, public"]
        WF["reusable workflows at a pinned SHA"]
        MOD["module github-oidc-roles"]
    end

    subgraph GH["GitHub, this repo, public"]
        PR["pull request"]
        CI["CI jobs, no AWS"]
        PL["plan job"]
        ENV["environment dev, owner approval"]
        DP["deploy job"]
        SEC["secrets: role ARNs, state bucket, budget email"]
    end

    subgraph AWS["AWS us-east-2, dev"]
        OIDC["IAM OIDC provider"]
        STS["STS"]
        ST["S3 Terraform state"]
        RES["baseline: Lambda, Runtime, table, KB, Gateway, guardrail"]
        CT["CloudTrail"]
    end

    BR -->|"1. git push"| PR
    PR -->|"2. tests, lint, build, e2e"| CI
    PR -->|"3. OIDC token"| PL
    PL -->|"4. AssumeRoleWithWebIdentity"| STS
    STS --- OIDC
    PL -->|"5. read state, plan summary"| ST
    PR -->|"6. merge"| ENV
    ENV -->|"7. approved"| DP
    SEC -.-> PL
    SEC -.-> DP
    DP -->|"8. apply"| RES
    DP -->|"9. deploy-check, signed"| RES
    BS -.->|"once, by hand"| OIDC
    MOD -.->|"used by"| BS
    WF -.->|"called by"| CI
    WF -.->|"called by"| PL
    WF -.->|"called by"| DP
    STS -.->|"every assume is logged"| CT
```

| Who | Action | What happens |
| --- | --- | --- |
| Owner | push a branch, open a pull request | CI jobs, plan summary as a comment, `ci-ok` |
| Owner | merge | CI on `main`, plan, a pending deployment to `dev` |
| Owner | approve the `dev` deployment | apply, wait, `deploy-check` |
| Owner | run "cloud evals" from the Actions tab | `run-evals.sh --target cloud`, report as a job summary |
| Owner, rarely | rotate the GitHub token or YouTube key | stays local: `make cloud-apply` with the `.env.*` files (D7) |

## 4. Where it sits, and what we leave out

Left out of 7b, and planned:
- `java.yml` (Maven), `docker.yml` (ECR), and the `job_workflow_ref` trust pin (Slice 7c);
- `prod`, promotion from `dev`, release tags and rollback (Slice 8);
- the hosted UI and `static-site-deploy.yml` (Slice 8);
- alerts on pipeline failure, dashboards (6d).

Left out entirely:
- Gradle, pnpm and yarn (owner decision: Maven and npm only);
- self-hosted runners, Terraform Cloud, Atlantis, AWS CodePipeline (section 6);
- signing or attesting the bundle (a later hardening step).

## 5. AWS features in this slice

| Feature | What you learn |
| --- | --- |
| IAM OIDC identity provider | How AWS trusts an outside identity system (GitHub) |
| `sts:AssumeRoleWithWebIdentity` | Federation: temporary credentials from a signed token |
| Trust-policy condition keys `token.actions.githubusercontent.com:aud` and `:sub` | The real security boundary of a federated role |
| Explicit `Deny` in an identity policy | Stopping CI from editing its own roles, whatever else is allowed |
| CloudTrail event history | Seeing each pipeline assume and each Terraform call, with the session name |
| S3 native state locking in CI | Why a cancelled apply leaves a lock, and how to release it |

## 6. Alternatives and trade-offs

| Option | For | Against | Proposal |
| --- | --- | --- | --- |
| **A shared `ci-templates` repo of reusable workflows**, this repo the first caller | One place for Python, Node, Java, Docker and Terraform repos; versioned; tested by its own samples | A second repo, tags and a self-test to maintain | **Use** (owner decision, D1) |
| Workflows only in this repo | Simplest, next to the code | Copied into every new repo, and they drift | No |
| Composite actions only, no reusable workflows | Finer-grained | Each repo rebuilds jobs, permissions and the approval gate | Only for setup steps |
| AWS CodePipeline and CodeBuild | Stays inside AWS | Pays per minute, less common for PR checks | No |
| Terraform Cloud or Atlantis | Plan comments built in | Another service and token | No |
| Long-lived IAM user keys in GitHub secrets | Simple | A key that never expires and works from anywhere | **Never** |
| AdministratorAccess on the deploy role | Never blocks Terraform | Any merged workflow change owns the account | No (D5) |

## 7. Cost (ADR 0002)

| Item | Estimate |
| --- | --- |
| GitHub Actions on a public repo, standard runners | **$0**, no minute limit |
| IAM OIDC provider, roles, STS, CloudTrail event history | **$0** |
| A deploy with `deploy-check` (Bedrock calls of the journey, Lambda, Runtime) | about $0.05 |
| A cloud evaluation run by hand (Haiku) | about $1.00, which is why it is never scheduled (D8) |
| Idle | **$0** |
| The slice's own cloud runs (bootstrap, 3 to 5 deploys, one manual evaluation) | about $1.25 |

If the repository were made private, the free plan gives 2,000 minutes a month. A full CI run is
expected to take 10 to 15 runner minutes (to be measured).

## 8. Security, privacy and failure modes

- **No AWS keys anywhere:** OIDC only. `budget_email`, the state bucket and the role ARNs are
  environment secrets. The GitHub token and YouTube key never go to GitHub (D7).
- **Public logs:** summaries only, no resource attributes, masked secrets.
- **Forks:** no token, no secrets, no AWS.
- **Third-party code:** actions pinned by SHA; `pull_request_target` is never used (it runs fork
  code with the repository's rights).
- **Failures:**

  | Case | Result |
  | --- | --- |
  | A gate fails on a pull request | `ci-ok` red, the merge is blocked |
  | The plan role's trust does not match | `AccessDenied` at the assume step, nothing read |
  | The policy check finds a banned or always-on resource | the deploy job stops before apply |
  | `apply` fails midway | the job is red; the state is consistent per resource; fix forward with a new pull request |
  | `deploy-check` fails | the job is red; previous artifact versions stay in S3; a real rollback comes in Slice 8 |
  | A deploy is cancelled during apply | a stale lock; released with `terraform force-unlock` (documented) |

## 9. What to observe while we build

- The JWT claims of a real job (printed without the signature) next to the trust policy that
  accepted them.
- A denied assume: the same workflow from a branch outside the `dev` environment.
- CloudTrail: `AssumeRoleWithWebIdentity` events and the Terraform calls under the CI session
  name.
- Runner minutes and duration of each job, cold and with caches.

## 10. Read first

- [Configuring OpenID Connect in Amazon Web Services (GitHub)](https://docs.github.com/en/actions/security-for-github-actions/security-hardening-your-deployments/configuring-openid-connect-in-amazon-web-services)
- [Create an OIDC identity provider in IAM](https://docs.aws.amazon.com/IAM/latest/UserGuide/id_roles_providers_create_oidc.html)
- [Security hardening for GitHub Actions](https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions)
- [Managing environments for deployment (GitHub)](https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-deployments/managing-environments-for-deployment)

## 11. Decisions for the owner

| # | Question | Proposed default |
| --- | --- | --- |
| D1 | Where the workflows live | **Decided:** a new public `ci-templates` repo, tagged `v1`; this repo calls it at a pinned SHA and keeps only its own jobs (e2e, bundle, evals, deploy-check, policy) |
| D2 | Publishing the code | Keep the repo **public**. Scan every commit with gitleaks first; then push the history on a `slice-07b-github-actions` branch and merge it to `main` by the first pull request, which is also CI's first proof |
| D3 | CI scope | backend, frontend, e2e, infra, bundle, evals-fake, with path filters and one required check `ci-ok`; the Langfuse trace check stays local |
| D4 | AWS access | OIDC, no stored keys; `ci-plan` (pull requests and `main`, read-only) and `ci-deploy` (environment `dev` only); the account's OIDC provider in `ci-templates/infra/aws-account`, the roles from the `github-oidc-roles` module called by this repo's `infra/bootstrap`; all applied only by you |
| D5 | Deploy role scope | Service actions on `study-planner*` resources only, IAM changes on `study-planner-*` roles only, an explicit deny on the CI roles and the OIDC provider; not AdministratorAccess |
| D6 | The pipeline | Merge, plan summary, your approval of `dev`, then plan, policy check, apply and `deploy-check` in one job; one deploy at a time; summaries only in public logs |
| D7 | Third-party keys | Never in GitHub. The two key variables become optional, so plan and apply work without them; rotation stays local (`make cloud-apply`) |
| D8 | Cloud evaluation | By hand only (`workflow_dispatch`), about $1 a run; `deploy-check` after every deploy |
| D9 | Supply chain | Actions pinned by commit SHA, `permissions: {}` by default, Dependabot for actions weekly, no `pull_request_target` |
| D10 | `main` protection | Ruleset: pull request required, `ci-ok` required, no force push or deletion, no required review |
