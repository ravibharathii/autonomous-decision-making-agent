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
class PlanActivity:
    """One ordered topic in a study plan."""

    sequence: int
    topic_id: str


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

