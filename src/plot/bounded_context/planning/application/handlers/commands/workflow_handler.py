from dataclasses import dataclass
from typing import Protocol

from plot.bounded_context.planning.application.dtos.plan_dto import PlanDto
from plot.bounded_context.planning.application.dtos.task_dto import DefinitionDto
from plot.bounded_context.planning.application.ports.transactions.i_planning_unit_of_work import (
    IPlanningUnitOfWork,
)
from plot.bounded_context.planning.domain.entities.plan import Plan
from plot.bounded_context.planning.domain.entities.task import TaskDefinition
from plot.exceptions.planning_errors import UnknownPlan
from plot.utils import FrozenObject


class WorkflowCommand(Protocol):
    def apply(self, plan: Plan) -> bool: ...


class PutTask(FrozenObject):
    definition: DefinitionDto

    def apply(self, plan: Plan) -> bool:
        return plan.put(TaskDefinition(**self.definition.model_dump()))


class SealPlan(FrozenObject):
    def apply(self, plan: Plan) -> bool:
        return plan.seal()


@dataclass
class WorkflowHandler:
    uow: IPlanningUnitOfWork

    async def handle(self, plan_id: str, command: WorkflowCommand) -> PlanDto:
        async with self.uow.write() as repository:
            plan = await repository.find(plan_id)
            if plan is None:
                raise UnknownPlan(f"Plan {plan_id!r} does not exist.")
            if not command.apply(plan):
                return PlanDto.from_plan(plan, "unchanged")
            await repository.save(plan)
            return PlanDto.from_plan(plan, "saved")
