"""Slice 5c: the app role may invoke exactly the catalog's models, from the same file (AC-02)."""

import re
from pathlib import Path

from study_planner_api.model_catalog import CATALOG

BASELINE = Path(__file__).resolve().parents[3] / "infra" / "baseline"
MAIN_TF = (BASELINE / "main.tf").read_text()
MODELS_TF = (BASELINE / "models.tf").read_text()
VARIABLES_TF = (BASELINE / "variables.tf").read_text()


def _block(text: str, start: str) -> str:
    begin = text.index(start)
    depth = 0
    for index in range(text.index("{", begin), len(text)):
        depth += {"{": 1, "}": -1}.get(text[index], 0)
        if depth == 0:
            return text[begin : index + 1]
    raise AssertionError(start)


def test_terraform_reads_the_same_catalog_file_the_api_uses() -> None:
    assert 'file("${path.module}/../../backend/src/study_planner_api/model_catalog.json")' in (
        MODELS_TF
    )
    for name in ("inference_profile_id", "foundation_model_id", "model_regions"):
        assert f'variable "{name}"' not in VARIABLES_TF


def test_profiles_and_their_regions_or_base_models_in_region_only() -> None:
    assert 'startswith(m.model_id, "us.")' in MODELS_TF
    assert "inference-profile/${m.model_id}" in MODELS_TF
    assert "foundation-model/${m.foundation_model}" in MODELS_TF
    for model in CATALOG:
        if model.model_id.startswith("us."):
            assert len(model.regions) == 3
        else:
            assert model.regions == ("us-east-2",)
            assert model.model_id == model.foundation_model


def test_the_app_role_invokes_only_catalog_models_and_reads_prices() -> None:
    app = MAIN_TF[
        MAIN_TF.index("app_policy_statements = [") : MAIN_TF.index(
            'resource "aws_iam_role_policy" "app"'
        )
    ]
    invoke = re.search(r'Sid\s+= "InvokeCatalogModelsOnly"(.*?)\n\s*\}', app, re.S)
    assert invoke is not None
    assert "Resource = local.catalog_model_arns" in invoke.group(1)
    assert "*" not in invoke.group(1)
    pricing = re.search(r'Sid\s+= "ReadPublicPricesOnly"(.*?)\n\s*\}', app, re.S)
    assert pricing is not None
    assert re.findall(r'"([\w-]+:\w+)"', pricing.group(1)) == ["pricing:GetProducts"]
