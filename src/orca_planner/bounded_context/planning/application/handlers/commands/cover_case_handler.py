from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto
from orca_planner.bounded_context.planning.application.ports.transactions.i_planning_unit_of_work import (
    IPlanningUnitOfWork,
)
from orca_planner.exceptions.planning_errors import UnknownPlan


@dataclass(frozen=True)
class CoverCase:
    id: str
    case_number: int
    document: str


@dataclass
class CoverCaseHandler:
    uow: IPlanningUnitOfWork

    async def handle(self, command: CoverCase) -> PlanDto:
        async with self.uow.write() as repository:
            plan = await repository.find(command.id)
            if plan is None:
                raise UnknownPlan(f"Plan {command.id!r} does not exist.")
            if not plan.cover(command.case_number, command.document):
                return PlanDto.from_plan(plan, "unchanged")
            await repository.save(plan)
            return PlanDto.from_plan(plan, "saved")
