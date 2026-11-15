"""Shared test doubles and fixtures."""

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from study_planner_api.domain import StudyPlan
from study_planner_api.main import create_app
from study_planner_api.repository import PlanAlreadyExistsError


class FakePlanRepository:
    """Small test repository that implements the production repository contract."""

    def __init__(self) -> None:
        self.plans: dict[str, StudyPlan] = {}

    def create(self, plan: StudyPlan) -> None:
        if plan.plan_id in self.plans:
            raise PlanAlreadyExistsError(plan.plan_id)
        self.plans[plan.plan_id] = plan

    def get(self, plan_id: str) -> StudyPlan | None:
        return self.plans.get(plan_id)


@pytest.fixture
def repository() -> FakePlanRepository:
    """Return a fresh repository for every test."""
    return FakePlanRepository()


@pytest.fixture
def client(repository: FakePlanRepository) -> Iterator[TestClient]:
    """Return a test client with isolated persistence."""
    with TestClient(create_app(repository)) as test_client:
        yield test_client

