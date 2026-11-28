"""Domain models for deterministic study planning."""

from dataclasses import dataclass


class CurriculumError(ValueError):
    """Raised when a curriculum cannot produce a valid topic order."""


@dataclass(frozen=True)
class Topic:
    """One curriculum topic and its prerequisite topic identifiers."""

    topic_id: str
    prerequisites: tuple[str, ...] = ()
    title: str = ""  # display title (Slice 5d); empty means "derive it from the ID"

    @property
    def label(self) -> str:
        return self.title or " ".join(word.capitalize() for word in self.topic_id.split("-"))


@dataclass(frozen=True)
class PlanTopic:
    """A topic as a plan version stored it (Slice 5d): curriculum changes never alter it."""

    topic_id: str
    title: str
    prerequisites: tuple[str, ...]


@dataclass(frozen=True)
class FocusMetadata:
    """Which curated topic the goal picked, how, and at what cost (Slice 5d)."""

    topic_id: str  # a topic ID, or "whole_subject"
    reason: str
    source: str  # agent | fallback | keyword
    method: str  # native | strands | keyword | none
    provider: str
    model_id: str
    latency_ms: int
    fallback_reason: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class Curriculum:
    """A versioned collection of topics for one subject."""

    subject_id: str
    display_name: str
    topics: tuple[Topic, ...]


@dataclass(frozen=True)
class GeneratedCurriculum:
    """A curriculum the plan's model generated for a typed subject (Slice 5e), stored with the
    plan (META.curriculum) so every version, revision and rule reads the same topics."""

    subject_name: str
    topics: tuple[Topic, ...]
    generator_model: str
    provider: str
    method: str  # native | strands | deterministic
    attempts: int
    latency_ms: int
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_micro_usd: int | None = None
    price_as_of: str | None = None


@dataclass(frozen=True)
class ResourcePick:
    """One free resource shown for a topic (Slice 5f). The URL was built by code from the ID."""

    kind: str  # video | book | article | course
    resource_id: str
    title: str
    source: str
    url: str
    reason: str


@dataclass(frozen=True)
class TopicResources:
    """The free resources found for one topic of a plan, and how they were chosen (Slice 5f)."""

    topic_id: str
    picks: tuple[ResourcePick, ...]
    source: str  # agent | fallback
    method: str  # native | strands | deterministic
    provider: str
    model_id: str
    found_at: str
    missing: tuple[str, ...] = ()  # kinds whose search failed
    videos: str = "ok"  # ok | resting (the daily YouTube limit) | unavailable
    fallback_reason: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_micro_usd: int | None = None
    price_as_of: str | None = None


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
class AwsUpdate:
    """A recent AWS What's New announcement the agent attached to a topic (Slice 5a)."""

    update_id: str
    title: str
    url: str
    published: str


@dataclass(frozen=True)
class PlanActivity:
    """One ordered topic in a study plan."""

    sequence: int
    topic_id: str
    explanation: str | None = None
    suggested_minutes: int | None = None
    citations: tuple[Citation, ...] = ()
    updates: tuple[AwsUpdate, ...] = ()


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
    cost_micro_usd: int | None = None  # tokens x the model's prices (Slice 5c); USD = / 1e6
    price_as_of: str | None = None


PROGRESS_STATUSES = ("not_started", "in_progress", "done")


@dataclass(frozen=True)
class TopicProgress:
    """A learner's recorded progress on one topic of a plan (kept per topic across versions)."""

    topic_id: str
    status: str
    updated_at: str


@dataclass(frozen=True)
class ConstraintChange:
    """One learner constraint that a revision changed (values as display text)."""

    field: str
    before: str
    after: str


@dataclass(frozen=True)
class TopicMinutesChange:
    """A topic whose suggested minutes differ from the previous version."""

    topic_id: str
    before: int | None
    after: int | None


@dataclass(frozen=True)
class WhatChanged:
    """What a revision changed, computed by code against the previous version."""

    constraints: tuple[ConstraintChange, ...]
    topics: tuple[TopicMinutesChange, ...]
    frozen_topics: tuple[str, ...]
    topics_added: tuple[str, ...] = ()  # Slice 5d: a revision with a new goal can change the path
    topics_removed: tuple[str, ...] = ()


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
    learner_id: str | None = None
    created_at: str | None = None
    progress: tuple[TopicProgress, ...] = ()
    reason: str | None = None  # why the learner revised (versions above 1)
    what_changed: WhatChanged | None = None
    latest_version: int | None = None  # set when read from storage; None means this version
    model_id: str | None = None  # the catalog model the learner chose (Slice 5c); None before
    topics: tuple[PlanTopic, ...] = ()  # the version's own topics (Slice 5d); () before
    focus: FocusMetadata | None = None
    curriculum: GeneratedCurriculum | None = None  # Slice 5e: set for a typed subject only
    resources: tuple[TopicResources, ...] = ()  # Slice 5f: per topic, shared by every version


@dataclass(frozen=True)
class PlanVersionSummary:
    """One entry in a plan's version history."""

    version: int
    created_at: str | None
    reason: str | None
    weekly_minutes: int
    target_weeks: int
    goal: str


@dataclass(frozen=True)
class PlanSummary:
    """One entry in a learner's plan list."""

    plan_id: str
    subject_id: str
    goal: str
    status: str
    created_at: str


@dataclass(frozen=True)
class PlanPage:
    """One page of a learner's plans, newest first."""

    plans: tuple[PlanSummary, ...]
    next_cursor: str | None
