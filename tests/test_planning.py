import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest

from orca_planner.bounded_context.planning.application.handlers.commands.create_plan_handler import (
    CreatePlan,
    CreatePlanHandler,
)
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.bounded_context.planning.domain.repositories.i_plan_repository import (
    IPlanRepository,
)
from orca_planner.exceptions.planning_errors import PlanExists


class MemoryPlans:
    def __init__(self) -> None:
        self.plans: dict[str, Plan] = {}

    @asynccontextmanager
    async def write(self, *, create: bool = False) -> AsyncIterator[IPlanRepository]:
        yield self

    async def find(self, plan_id: str) -> Plan | None:
        return self.plans.get(plan_id)

    async def save(self, plan: Plan) -> None:
        self.plans[plan.id] = plan


def test_create_retry_returns_progress_and_preserves_original_request() -> None:
    store = MemoryPlans()
    handler = CreatePlanHandler(store)
    command = CreatePlan("csv", "Import CSV", ("empty file",))
    assert asyncio.run(handler.handle(command)).outcome == "saved"
    store.plans["csv"].specify("Return zero rows for an empty file")
    retry = asyncio.run(handler.handle(command))
    assert (retry.outcome, retry.next_step) == ("unchanged", "test_design")
    with pytest.raises(PlanExists):
        asyncio.run(handler.handle(CreatePlan("csv", "Import CSV", ())))
    assert store.plans["csv"].pending_cases == [1]
