"""Slice 5e: every read of a plan's curriculum goes through curriculum_for (AC-05)."""

import pytest

from study_planner_api.curricula import (
    AWS_BEDROCK_AGENTCORE,
    GENERATED_PREFIX,
    CurriculumNotFoundError,
    curated_by_name,
    curriculum_for,
)
from study_planner_api.domain import GeneratedCurriculum, StudyPlan, Topic

GENERATED = GeneratedCurriculum(
    subject_name="Kubernetes operators",
    topics=(Topic("kubernetes-basics", title="Kubernetes basics"),),
    generator_model="m",
    provider="bedrock",
    method="native",
    attempts=1,
    latency_ms=10,
)


def plan(subject_id: str, curriculum: GeneratedCurriculum | None = None) -> StudyPlan:
    return StudyPlan("p", "c", 1, "active", subject_id, "g", 60, 2, (), curriculum=curriculum)


def test_a_curated_plan_reads_the_curated_curriculum() -> None:
    assert curriculum_for(plan("aws-bedrock-agentcore")) is AWS_BEDROCK_AGENTCORE


def test_a_generated_plan_reads_its_own_curriculum() -> None:
    curriculum = curriculum_for(plan(f"{GENERATED_PREFIX}1", GENERATED))

    assert curriculum.subject_id == "generated-1"
    assert curriculum.display_name == "Kubernetes operators"
    assert curriculum.topics == GENERATED.topics


def test_a_retired_subject_is_still_not_found() -> None:
    with pytest.raises(CurriculumNotFoundError):
        curriculum_for(plan("retired-subject"))


@pytest.mark.parametrize(
    "name", ["AWS Bedrock AgentCore", "  aws bedrock agentcore ", "AZURE AI FOUNDRY"]
)
def test_a_typed_curated_name_finds_the_curated_curriculum(name: str) -> None:
    found = curated_by_name(name)

    assert found is not None and found.display_name.lower() == name.strip().lower()


def test_any_other_name_finds_nothing() -> None:
    assert curated_by_name("Kubernetes operators") is None
