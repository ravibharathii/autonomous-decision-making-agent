"""Persistence contract for study plans."""

from typing import Protocol

from study_planner_api.domain import PlanPage, StudyPlan, TopicProgress

PLANS_PAGE_SIZE = 20


class PlanAlreadyExistsError(RuntimeError):
    """Raised when a conditional create would overwrite an existing plan."""


class PlanNotFoundError(LookupError):
    """Raised when a plan does not exist or does not belong to the learner."""


class InvalidCursorError(ValueError):
    """Raised when a list cursor is malformed or belongs to another learner."""


class PlanRepository(Protocol):
    """Port implemented by authoritative plan persistence adapters."""

    def create(self, plan: StudyPlan) -> None:
        """Create a plan atomically without overwriting an existing version."""
        ...

    def get(self, plan_id: str) -> StudyPlan | None:
        """Return a complete plan with its progress, or None when it does not exist."""
        ...

    def list_by_learner(
        self, learner_id: str, cursor: str | None = None, limit: int = PLANS_PAGE_SIZE
    ) -> PlanPage:
        """Return one page of the learner's plans, newest first."""
        ...

    def record_progress(self, plan_id: str, learner_id: str, progress: TopicProgress) -> None:
        """Store progress on one topic if the plan exists and belongs to the learner."""
        ...
