"""Slice 5d: a curriculum that branches, and the path code builds from one focus (AC-01, AC-03)."""

import pytest

from study_planner_api.curricula import AWS_BEDROCK_AGENTCORE, AZURE_AI_FOUNDRY, list_curricula
from study_planner_api.domain import Curriculum, CurriculumError, PlanRequest, PlanTopic, Topic
from study_planner_api.planner import WHOLE_SUBJECT, create_plan, path_topic_ids

REQUEST = PlanRequest("aws-bedrock-agentcore", "Learn AgentCore Gateway", 180, 4)


def test_the_aws_curriculum_branches_and_keeps_its_first_five_topics() -> None:
    topics = {topic.topic_id: topic for topic in AWS_BEDROCK_AGENTCORE.topics}

    assert list(topics)[:5] == [
        "agent-fundamentals",
        "strands-fundamentals",
        "bedrock-models",
        "tools-and-mcp",
        "agentcore-runtime",
    ]
    assert topics["tools-and-mcp"].prerequisites == ("bedrock-models",)
    assert topics["agentcore-runtime"].prerequisites == ("tools-and-mcp",)
    assert topics["agentcore-memory"].prerequisites == ("bedrock-models",)
    assert topics["agentcore-gateway"].prerequisites == ("tools-and-mcp",)
    assert topics["agentcore-identity"].prerequisites == ("agentcore-gateway",)
    assert topics["agentcore-observability"].prerequisites == ("agentcore-runtime",)
    assert topics["tools-and-mcp"].title == "Tools and MCP"


@pytest.mark.parametrize("curriculum", list_curricula())
def test_every_curriculum_is_valid_and_titled(curriculum: Curriculum) -> None:
    assert all(topic.title for topic in curriculum.topics)
    assert len(path_topic_ids(curriculum, WHOLE_SUBJECT)) == len(curriculum.topics)


@pytest.mark.parametrize(
    ("focus", "path"),
    [
        (
            "agentcore-gateway",
            [
                "agent-fundamentals",
                "strands-fundamentals",
                "bedrock-models",
                "tools-and-mcp",
                "agentcore-gateway",
            ],
        ),
        (
            "agentcore-memory",
            ["agent-fundamentals", "strands-fundamentals", "bedrock-models", "agentcore-memory"],
        ),
        ("agent-fundamentals", ["agent-fundamentals"]),
    ],
)
def test_the_path_is_the_focus_and_its_prerequisites_in_order(focus: str, path: list[str]) -> None:
    assert path_topic_ids(AWS_BEDROCK_AGENTCORE, focus) == path


def test_a_branching_focus_keeps_every_prerequisite() -> None:
    path = path_topic_ids(AZURE_AI_FOUNDRY, "evaluation-and-tracing")

    assert path == [
        "agent-fundamentals",
        "foundry-projects",
        "azure-openai-models",
        "foundry-agent-service",
        "evaluation-and-tracing",
    ]


def test_an_unknown_focus_is_refused() -> None:
    with pytest.raises(CurriculumError, match="unknown focus"):
        path_topic_ids(AWS_BEDROCK_AGENTCORE, "quantum-computing")


def test_a_plan_holds_its_path_and_a_snapshot_of_its_topics() -> None:
    plan = create_plan(REQUEST, AWS_BEDROCK_AGENTCORE, "p", "c", focus_topic_id="agentcore-memory")

    assert [a.topic_id for a in plan.activities] == [
        "agent-fundamentals",
        "strands-fundamentals",
        "bedrock-models",
        "agentcore-memory",
    ]
    assert [a.sequence for a in plan.activities] == [1, 2, 3, 4]
    assert plan.topics[-1] == PlanTopic("agentcore-memory", "AgentCore Memory", ("bedrock-models",))
    whole = create_plan(REQUEST, AWS_BEDROCK_AGENTCORE, "p", "c")
    assert len(whole.activities) == len(whole.topics) == 9


def test_a_topic_without_a_title_is_labelled_from_its_id() -> None:
    assert Topic("tools-and-mcp").label == "Tools And Mcp"
    assert Topic("x", title="X ray").label == "X ray"


def test_rules_read_the_plan_s_own_topics_not_today_s_curriculum() -> None:
    from dataclasses import replace

    from study_planner_api.next_activity import topic_states
    from study_planner_api.planner import topics_of

    plan = create_plan(REQUEST, AWS_BEDROCK_AGENTCORE, "p", "c", focus_topic_id="agentcore-memory")
    changed = Curriculum(
        "aws-bedrock-agentcore",
        "AWS Bedrock AgentCore",
        tuple(replace(t, prerequisites=()) for t in AWS_BEDROCK_AGENTCORE.topics),
    )

    states = topic_states(plan, changed)

    assert [s.title for s in states][-1] == "AgentCore Memory"
    assert states[-1].prerequisites == ("bedrock-models",)  # from the snapshot
    legacy = replace(plan, topics=())
    assert topics_of(legacy, AWS_BEDROCK_AGENTCORE) == plan.topics
    assert topic_states(legacy, changed)[-1].prerequisites == ()  # derived from today's curriculum
