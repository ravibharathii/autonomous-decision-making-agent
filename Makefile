# Infrastructure workflow (ADR 0002). Terraform runs as the owner's default AWS profile.
TF := terraform
BOOTSTRAP := infra/bootstrap
BASELINE := infra/baseline
POLICY := cd backend && uv run python -m study_planner_infra.allowlist

.PHONY: infra-check cloud-bootstrap cloud-plan cloud-apply cloud-up cloud-down cloud-outputs

## Offline gates: formatting, validation, security scan. No AWS calls.
infra-check:
	$(TF) fmt -check -recursive infra
	$(TF) -chdir=$(BOOTSTRAP) init -backend=false -input=false >/dev/null
	$(TF) -chdir=$(BOOTSTRAP) validate
	$(TF) -chdir=$(BASELINE) init -backend=false -input=false >/dev/null
	$(TF) -chdir=$(BASELINE) validate
	checkov -d infra --framework terraform --quiet --compact

## One-time: create the S3 state bucket (local state), then write backend.hcl for the baseline.
cloud-bootstrap:
	$(TF) -chdir=$(BOOTSTRAP) init -input=false >/dev/null
	$(TF) -chdir=$(BOOTSTRAP) apply -input=false -auto-approve
	./scripts/write-backend-config.sh

## Plan the baseline and enforce the pay-per-use policy on the real plan.
cloud-plan:
	@test -f $(BASELINE)/backend.hcl || (echo "Run 'make cloud-bootstrap' first." && exit 1)
	@test -f $(BASELINE)/terraform.tfvars || (echo "Create $(BASELINE)/terraform.tfvars containing budget_email" && exit 1)
	$(TF) -chdir=$(BASELINE) init -input=false -reconfigure -backend-config=backend.hcl >/dev/null
	$(TF) -chdir=$(BASELINE) plan -input=false -out=baseline.tfplan
	$(TF) -chdir=$(BASELINE) show -json baseline.tfplan > $(BASELINE)/plan.json
	$(POLICY) ../$(BASELINE)/plan.json

## Apply exactly the reviewed plan.
cloud-apply:
	$(TF) -chdir=$(BASELINE) apply -input=false baseline.tfplan
	./scripts/set-span-retention.sh

cloud-up: cloud-bootstrap cloud-plan cloud-apply

## Remove everything except the state bucket.
cloud-down:
	$(TF) -chdir=$(BASELINE) init -input=false -reconfigure -backend-config=backend.hcl >/dev/null
	$(TF) -chdir=$(BASELINE) destroy -input=false

cloud-outputs:
	$(TF) -chdir=$(BASELINE) output
