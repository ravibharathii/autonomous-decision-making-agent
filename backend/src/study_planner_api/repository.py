"""Persistence contract for study plans."""

from typing import Protocol

from study_planner_api.domain import (
    PlanPage,
    PlanVersionSummary,
    StudyPlan,
    TopicProgress,
    TopicResources,
)

PLANS_PAGE_SIZE = 20


class PlanAlreadyExistsError(RuntimeError):
    """Raised when a conditional create would overwrite an existing plan."""


class PlanNotFoundError(LookupError):
    """Raised when a plan does not exist or does not belong to the learner."""


class InvalidCursorError(ValueError):
    """Raised when a list cursor is malformed or belongs to another learner."""


class VersionConflictError(RuntimeError):
    """Raised when a new version is not based on the latest one (or not by the owner)."""


class PlanRepository(Protocol):
    """Port implemented by authoritative plan persistence adapters."""

    def create(self, plan: StudyPlan) -> None:
        """Create a plan atomically without overwriting an existing version."""
        ...

    def get(self, plan_id: str) -> StudyPlan | None:
        """Return the latest version of a plan with its progress, or None."""
        ...

    def get_version(self, plan_id: str, version: int) -> StudyPlan | None:
        """Return one version of a plan, as created, with today's progress, or None."""
        ...

    def list_versions(self, plan_id: str) -> tuple[PlanVersionSummary, ...] | None:
        """Return every version's summary, oldest first, or None when the plan does not exist."""
        ...

    def create_version(self, plan: StudyPlan, expected_version: int) -> None:
        """Store plan.version atomically, only if expected_version is still the latest and the
        plan belongs to plan.learner_id; otherwise raise VersionConflictError."""
        ...

    def list_by_learner(
        self, learner_id: str, cursor: str | None = None, limit: int = PLANS_PAGE_SIZE
    ) -> PlanPage:
        """Return one page of the learner's plans, newest first."""
        ...

    def record_progress(self, plan_id: str, learner_id: str, progress: TopicProgress) -> None:
        """Store progress on one topic if the plan exists and belongs to the learner."""
        ...

    def put_resources(self, plan_id: str, learner_id: str, resources: TopicResources) -> None:
        """Store one topic's free resources (Slice 5f) if the plan belongs to the learner."""
        ...
