from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto
from orca_planner.bounded_context.planning.application.ports.transactions.i_planning_unit_of_work import (
    IPlanningUnitOfWork,
)
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.exceptions.planning_errors import PlanExists


@dataclass(frozen=True)
class CreatePlan:
    id: str
    request: str
    requested_tests: tuple[str, ...]


@dataclass
class CreatePlanHandler:
    uow: IPlanningUnitOfWork

    async def handle(self, command: CreatePlan) -> PlanDto:
        plan = Plan.create(command.id, command.request, list(command.requested_tests))
        async with self.uow.write(create=True) as repository:
            existing = await repository.find(plan.id)
            if existing is None:
                await repository.save(plan)
                return PlanDto.from_plan(plan, "saved")
            if existing.request == plan.request and (
                [c.request for c in existing.cases] == [c.request for c in plan.cases]
            ):
                return PlanDto.from_plan(existing, "unchanged")
            raise PlanExists(f"Plan {plan.id!r} already exists with different inputs.")
