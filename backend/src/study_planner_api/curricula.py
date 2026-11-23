"""Configured curricula available in Slice 1."""

from study_planner_api.domain import Curriculum, StudyPlan, Topic

GENERATED_PREFIX = "generated-"  # Slice 5e: a generated subject's ID can never be a curated one


class CurriculumNotFoundError(LookupError):
    """Raised when a subject has no configured curriculum."""


AWS_BEDROCK_AGENTCORE = Curriculum(
    subject_id="aws-bedrock-agentcore",
    display_name="AWS Bedrock AgentCore",
    topics=(
        Topic("agent-fundamentals", title="Agent Fundamentals"),
        Topic("strands-fundamentals", ("agent-fundamentals",), "Strands Fundamentals"),
        Topic("bedrock-models", ("strands-fundamentals",), "Bedrock Models"),
        Topic("tools-and-mcp", ("bedrock-models",), "Tools and MCP"),
        Topic("agentcore-runtime", ("tools-and-mcp",), "AgentCore Runtime"),
        # Slice 5d: branches, so a goal can choose a path. The first five are unchanged.
        Topic("agentcore-memory", ("bedrock-models",), "AgentCore Memory"),
        Topic("agentcore-gateway", ("tools-and-mcp",), "AgentCore Gateway"),
        Topic("agentcore-identity", ("agentcore-gateway",), "AgentCore Identity"),
        Topic("agentcore-observability", ("agentcore-runtime",), "AgentCore Observability"),
    ),
)


AZURE_AI_FOUNDRY = Curriculum(
    subject_id="azure-ai-foundry",
    display_name="Azure AI Foundry",
    topics=(
        Topic("agent-fundamentals", title="Agent Fundamentals"),
        Topic("foundry-projects", ("agent-fundamentals",), "Foundry Projects"),
        Topic("azure-openai-models", ("foundry-projects",), "Azure OpenAI Models"),
        Topic("foundry-agent-service", ("foundry-projects",), "Foundry Agent Service"),
        Topic("tools-and-connectors", ("foundry-agent-service",), "Tools and Connectors"),
        Topic(
            "evaluation-and-tracing",
            ("azure-openai-models", "foundry-agent-service"),
            "Evaluation and Tracing",
        ),
    ),
)


CURRICULA = {
    curriculum.subject_id: curriculum for curriculum in (AWS_BEDROCK_AGENTCORE, AZURE_AI_FOUNDRY)
}


def list_curricula() -> tuple[Curriculum, ...]:
    """Return every configured curriculum in configuration order."""
    return tuple(CURRICULA.values())


def get_curriculum(subject_id: str) -> Curriculum:
    """Return the configured curriculum for a subject."""
    try:
        return CURRICULA[subject_id]
    except KeyError as error:
        raise CurriculumNotFoundError(subject_id) from error


def curated_by_name(name: str) -> Curriculum | None:
    """The curated curriculum whose display name the learner typed (ignoring case), if any."""
    wanted = name.strip().lower()
    return next((c for c in CURRICULA.values() if c.display_name.lower() == wanted), None)


def curriculum_for(plan: StudyPlan) -> Curriculum:
    """The plan's curriculum: its own stored one when generated (Slice 5e), else the curated."""
    if plan.curriculum is not None:
        return Curriculum(plan.subject_id, plan.curriculum.subject_name, plan.curriculum.topics)
    return get_curriculum(plan.subject_id)
