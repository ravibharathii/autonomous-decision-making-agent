# Infrastructure workflow (ADR 0002). Terraform runs as the owner's default AWS profile.
TF := terraform
BOOTSTRAP := infra/bootstrap
BASELINE := infra/baseline
CI_ROLES := infra/ci
POLICY := cd backend && uv run python -m study_planner_infra.allowlist
# Slice 5b: the GitHub token is read from the git-ignored .env.github into an ephemeral variable,
# for plan and apply alike; it is never written to the plan file or state. Slice 5f: the YouTube
# key, from the git-ignored .env.youtube, the same way.
GITHUB_TOKEN_ENV := test -f .env.github || (echo "Create .env.github with GITHUB_TOKEN=..." && exit 1); \
	test -f .env.youtube || (echo "Create .env.youtube with YOUTUBE_API_KEY=..." && exit 1); \
	set -a; . ./.env.github; . ./.env.youtube; set +a; export TF_VAR_github_token="$$GITHUB_TOKEN"; \
	export TF_VAR_youtube_api_key="$$YOUTUBE_API_KEY";

.PHONY: infra-check cloud-bootstrap cloud-plan cloud-apply cloud-up cloud-down cloud-outputs deploy deploy-check ci-roles

## Offline gates: formatting, validation, security scan. No AWS calls.
infra-check:
	$(TF) fmt -check -recursive infra
	$(TF) -chdir=$(BOOTSTRAP) init -backend=false -input=false >/dev/null
	$(TF) -chdir=$(BOOTSTRAP) validate
	$(TF) -chdir=$(BASELINE) init -backend=false -input=false >/dev/null
	$(TF) -chdir=$(BASELINE) validate
	$(TF) -chdir=$(CI_ROLES) init -backend=false -input=false >/dev/null
	$(TF) -chdir=$(CI_ROLES) validate
	checkov -d infra --framework terraform --quiet --compact

## One-time: create the S3 state bucket (local state), then write backend.hcl for the baseline.
cloud-bootstrap:
	$(TF) -chdir=$(BOOTSTRAP) init -input=false >/dev/null
	$(TF) -chdir=$(BOOTSTRAP) apply -input=false -auto-approve
	./scripts/write-backend-config.sh

## Plan the baseline and enforce the pay-per-use policy on the real plan.
cloud-plan:
	./scripts/package.sh
	@test -f $(BASELINE)/backend.hcl || (echo "Run 'make cloud-bootstrap' first." && exit 1)
	@test -f $(BASELINE)/terraform.tfvars || (echo "Create $(BASELINE)/terraform.tfvars containing budget_email" && exit 1)
	$(TF) -chdir=$(BASELINE) init -input=false -reconfigure -backend-config=backend.hcl >/dev/null
	@$(GITHUB_TOKEN_ENV) $(TF) -chdir=$(BASELINE) plan -input=false -out=baseline.tfplan
	$(TF) -chdir=$(BASELINE) show -json baseline.tfplan > $(BASELINE)/plan.json
	$(POLICY) ../$(BASELINE)/plan.json

## Apply exactly the reviewed plan.
cloud-apply:
	@$(GITHUB_TOKEN_ENV) $(TF) -chdir=$(BASELINE) apply -input=false baseline.tfplan
	./scripts/set-span-retention.sh

cloud-up: cloud-bootstrap cloud-plan cloud-apply

## Remove everything except the state bucket.
cloud-down:
	$(TF) -chdir=$(BASELINE) init -input=false -reconfigure -backend-config=backend.hcl >/dev/null
	@$(GITHUB_TOKEN_ENV) $(TF) -chdir=$(BASELINE) destroy -input=false

cloud-outputs:
	$(TF) -chdir=$(BASELINE) output

## Slice 7: package the API and agents, plan, apply, and wait until the runtime is ready.
deploy: cloud-plan cloud-apply
	./scripts/wait-for-runtime.sh

## Slice 7: the acceptance journey against the hosted API, signed like the proxy.
deploy-check:
	./scripts/deploy-check.sh

## Slice 7b: the CI roles (OIDC), from the owner's machine only; CI cannot change its own roles.
## Needs the account's OIDC provider first (ci-templates/infra/aws-account). Shows the plan and asks.
ci-roles:
	$(TF) -chdir=$(CI_ROLES) init -input=false -reconfigure -backend-config=../baseline/backend.hcl >/dev/null
	$(TF) -chdir=$(CI_ROLES) apply -input=false
