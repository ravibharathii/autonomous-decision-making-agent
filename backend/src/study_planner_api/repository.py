"""Persistence contract for study plans."""

from typing import Protocol

from study_planner_api.domain import StudyPlan


class PlanAlreadyExistsError(RuntimeError):
    """Raised when a conditional create would overwrite an existing plan."""


class PlanRepository(Protocol):
    """Port implemented by authoritative plan persistence adapters."""

    def create(self, plan: StudyPlan) -> None:
        """Create a plan atomically without overwriting an existing version."""
        ...

    def get(self, plan_id: str) -> StudyPlan | None:
        """Return a complete plan or None when it does not exist."""
        ...

