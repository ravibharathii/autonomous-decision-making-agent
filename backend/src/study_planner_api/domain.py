"""Domain models for deterministic study planning."""

from dataclasses import dataclass


class CurriculumError(ValueError):
    """Raised when a curriculum cannot produce a valid topic order."""


@dataclass(frozen=True)
class Topic:
    """One curriculum topic and its prerequisite topic identifiers."""

    topic_id: str
    prerequisites: tuple[str, ...] = ()


@dataclass(frozen=True)
class Curriculum:
    """A versioned collection of topics for one subject."""

    subject_id: str
    display_name: str
    topics: tuple[Topic, ...]


@dataclass(frozen=True)
class PlanRequest:
    """Validated learner constraints used to create a plan."""

    subject_id: str
    goal: str
    weekly_minutes: int
    target_weeks: int


@dataclass(frozen=True)
class Citation:
    """A course material passage the agent cited, copied so a stored plan never changes."""

    chunk_id: str
    source_id: str
    title: str
    official_url: str
    version: str


@dataclass(frozen=True)
class PlanActivity:
    """One ordered topic in a study plan."""

    sequence: int
    topic_id: str
    explanation: str | None = None
    suggested_minutes: int | None = None
    citations: tuple[Citation, ...] = ()


@dataclass(frozen=True)
class GenerationMetadata:
    """How a plan was produced: by the agent, or by the deterministic baseline fallback."""

    source: str
    provider: str
    model_id: str
    prompt_version: str
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    fallback_reason: str | None = None
    searches: int | None = None
    model_turns: int | None = None


@dataclass(frozen=True)
class StudyPlan:
    """The authoritative representation of a generated study plan."""

    plan_id: str
    correlation_id: str
    version: int
    status: str
    subject_id: str
    goal: str
    weekly_minutes: int
    target_weeks: int
    activities: tuple[PlanActivity, ...]
    generation: GenerationMetadata | None = None

