from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto
from orca_planner.bounded_context.planning.application.ports.transactions.i_planning_unit_of_work import (
    IPlanningUnitOfWork,
)
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.bounded_context.planning.domain.entities.task import Task
from orca_planner.exceptions.planning_errors import PlanExists


@dataclass(frozen=True)
class CreatePlan:
    id: str
    hitl: bool


@dataclass
class CreatePlanHandler:
    uow: IPlanningUnitOfWork

    async def handle(self, command: CreatePlan) -> PlanDto:
        """Create an open plan with no tasks.

        Raises:
            InvalidIdentifier: If the ID is not a valid identifier.
            PlanExists: If the plan exists as a compiled one or with another hitl value.
        """
        plan = Plan.empty(command.id, hitl=command.hitl)
        async with self.uow.write(create=True) as repository:
            existing = await repository.find_plan(plan.id)
            if existing is None:
                await repository.save_plan(plan)
                return PlanDto.from_plan(plan, {}, "saved")
            if not (existing.open and existing.hitl == plan.hitl):
                raise PlanExists(f"Plan {plan.id!r} already exists with different inputs.")
            # Same settings: tasks added since do not make a repeated create a conflict.
            tasks: dict[str, Task] = {}
            for task_id in existing.tasks:
                found = await repository.find_task(task_id)
                if found is not None:
                    tasks[task_id] = found
            return PlanDto.from_plan(existing, tasks, "unchanged")
