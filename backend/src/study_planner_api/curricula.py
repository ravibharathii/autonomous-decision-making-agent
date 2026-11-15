"""Configured curricula available in Slice 1."""

from study_planner_api.domain import Curriculum, Topic


class CurriculumNotFoundError(LookupError):
    """Raised when a subject has no configured curriculum."""


AWS_BEDROCK_AGENTCORE = Curriculum(
    subject_id="aws-bedrock-agentcore",
    display_name="AWS Bedrock AgentCore",
    topics=(
        Topic("agent-fundamentals"),
        Topic("strands-fundamentals", prerequisites=("agent-fundamentals",)),
        Topic("bedrock-models", prerequisites=("strands-fundamentals",)),
        Topic("tools-and-mcp", prerequisites=("bedrock-models",)),
        Topic("agentcore-runtime", prerequisites=("tools-and-mcp",)),
    ),
)


AZURE_AI_FOUNDRY = Curriculum(
    subject_id="azure-ai-foundry",
    display_name="Azure AI Foundry",
    topics=(
        Topic("agent-fundamentals"),
        Topic("foundry-projects", prerequisites=("agent-fundamentals",)),
        Topic("azure-openai-models", prerequisites=("foundry-projects",)),
        Topic("foundry-agent-service", prerequisites=("foundry-projects",)),
        Topic("tools-and-connectors", prerequisites=("foundry-agent-service",)),
        Topic(
            "evaluation-and-tracing",
            prerequisites=("azure-openai-models", "foundry-agent-service"),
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

