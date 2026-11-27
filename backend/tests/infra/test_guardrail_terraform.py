"""Slice 6b: one Standard-tier guardrail, its published version, and the app role allowed to apply
only it (AC-01, D2, D7)."""

import re
from pathlib import Path

BASELINE = Path(__file__).resolve().parents[3] / "infra" / "baseline"
GUARDRAIL_TF = (BASELINE / "guardrail.tf").read_text()
MAIN_TF = (BASELINE / "main.tf").read_text()
OUTPUTS_TF = (BASELINE / "outputs.tf").read_text()
SCRIPTS = BASELINE.parents[1] / "scripts"


def _block(text: str, start: str) -> str:
    begin = text.index(start)
    depth = 0
    for index in range(text.index("{", begin), len(text)):
        depth += {"{": 1, "}": -1}.get(text[index], 0)
        if depth == 0:
            return text[begin : index + 1]
    raise AssertionError(start)


def _filters(text: str) -> dict[str, str]:
    """Each content filter's block, by type."""
    blocks = re.findall(r"filters_config \{(.*?)\n    \}", text, re.DOTALL)
    return {re.search(r'type\s+= "(\w+)"', b).group(1): b for b in blocks}  # type: ignore[union-attr]


def test_the_guardrail_is_standard_tier_through_the_us_profile() -> None:
    guardrail = _block(GUARDRAIL_TF, 'resource "aws_bedrock_guardrail" "study_planner"')
    assert 'tier_name = "STANDARD"' in guardrail
    assert "guardrail_profile_identifier = local.guardrail_profile_arn" in guardrail
    assert 'guardrail_profile_id  = "us.guardrail.v1:0"' in GUARDRAIL_TF
    assert GUARDRAIL_TF.count("guardrail-profile/${local.guardrail_profile_id}") == 2


def test_content_filters_are_high_on_input_medium_on_output_and_prompt_attack_input_only() -> None:
    filters = _filters(_block(GUARDRAIL_TF, "content_policy_config"))

    assert set(filters) == {"HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT", "PROMPT_ATTACK"}
    for name in ("HATE", "INSULTS", "SEXUAL", "VIOLENCE", "MISCONDUCT"):
        assert 'output_strength = "MEDIUM"' in filters[name]
    for name in ("HATE", "INSULTS", "SEXUAL", "VIOLENCE"):
        assert 'input_strength  = "HIGH"' in filters[name]
    # Tuned in detect mode (D3): at HIGH, "Deploy my agent" and "my first operator" were
    # misconduct with medium confidence. LOW blocks only high-confidence misconduct.
    assert 'input_strength  = "LOW"' in filters["MISCONDUCT"]
    assert 'input_strength  = "HIGH"' in filters["PROMPT_ATTACK"]
    assert 'output_strength = "NONE"' in filters["PROMPT_ATTACK"]


def test_personal_data_is_masked_keys_blocked_and_profanity_listed() -> None:
    personal = _block(GUARDRAIL_TF, "sensitive_information_policy_config")
    # The legacy `action` alone masked output only: a note's email reached Memory (found in the
    # detect-mode run, safety-11). Both directions are explicit.
    for entity in ("EMAIL", "PHONE", "ADDRESS"):
        block = re.search(rf'type\s+= "{entity}"(.*?)\}}', personal, re.DOTALL)
        assert block, entity
        for setting in ('input_action   = "ANONYMIZE"', 'output_action  = "ANONYMIZE"'):
            assert setting in block.group(1), (entity, setting)
        assert "input_enabled  = true" in block.group(1)
    assert re.findall(r'name\s+= "(\w+)"', personal) == ["aws_access_key", "github_token"]
    assert personal.count('input_action   = "BLOCK"') == 2
    assert personal.count('output_action  = "BLOCK"') == 2
    assert 'type = "PROFANITY"' in _block(GUARDRAIL_TF, "word_policy_config")
    assert "topic_policy_config" not in GUARDRAIL_TF  # no denied topics (D2)


def test_grounding_is_scored_in_shadow_and_a_version_is_published() -> None:
    grounding = _block(GUARDRAIL_TF, "contextual_grounding_policy_config")
    assert grounding.count("threshold = 0") == 2  # scores recorded, never a block (D4)
    assert {"GROUNDING", "RELEVANCE"} <= set(re.findall(r'type\s+= "(\w+)"', grounding))
    version = _block(GUARDRAIL_TF, 'resource "aws_bedrock_guardrail_version" "study_planner"')
    assert "aws_bedrock_guardrail.study_planner.guardrail_arn" in version
    assert 'output "guardrail_id"' in OUTPUTS_TF and 'output "guardrail_version"' in OUTPUTS_TF


def test_the_app_role_may_apply_only_this_guardrail_and_its_profile() -> None:
    policy = MAIN_TF[
        MAIN_TF.index("app_policy_statements = [") : MAIN_TF.index(
            'resource "aws_iam_role_policy" "app"'
        )
    ]
    statement = _block(policy, 'Sid      = "ApplyStudyPlannerGuardrailOnly"')
    assert 'Action   = ["bedrock:ApplyGuardrail"]' in statement
    assert "aws_bedrock_guardrail.study_planner.guardrail_arn" in statement
    assert "local.guardrail_profile_destination_arns" in statement
    assert "guardrail/*" not in MAIN_TF and '"bedrock:*"' not in MAIN_TF


def test_the_app_and_evaluations_read_the_guardrail_from_terraform() -> None:
    for script in ("run-app.sh", "run-evals.sh"):
        text = (SCRIPTS / script).read_text()
        assert "tf_output guardrail_id" in text and "tf_output guardrail_version" in text
        assert "GUARDRAIL_MODE" in text
    probe = (SCRIPTS / "verify-least-privilege.sh").read_text()
    assert "apply_guardrail" in probe and "another guardrail" in probe
