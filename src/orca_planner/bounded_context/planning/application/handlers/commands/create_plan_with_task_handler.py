from dataclasses import dataclass, field

from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto
from orca_planner.bounded_context.planning.application.handlers.commands.member_task import (
    task_inputs,
)
from orca_planner.bounded_context.planning.application.ports.i_workflows import IWorkflowCatalog
from orca_planner.bounded_context.planning.application.ports.transactions.i_planning_unit_of_work import (
    IPlanningUnitOfWork,
)
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.bounded_context.planning.domain.entities.task import Task, WorkflowPin
from orca_planner.bounded_context.planning.domain.services.transitions import transitions
from orca_planner.exceptions.planning_errors import (
    IncompleteStepDefinition,
    PlanExists,
    TaskExists,
)


@dataclass(frozen=True)
class CreatePlanWithTask:
    """The one-task shortcut: an open plan and one task, both named `id`."""

    id: str
    request: str
    hitl: bool
    workflow: str | None = None
    params: dict[str, str] = field(default_factory=dict)


@dataclass
class CreatePlanWithTaskHandler:
    uow: IPlanningUnitOfWork
    catalog: IWorkflowCatalog

    async def handle(self, command: CreatePlanWithTask) -> PlanDto:
        """Create an open plan and its one task in a single unit of work.

        Raises:
            InvalidIdentifier: If the ID breaks the identifier grammar; nothing is written.
            IncompleteStepDefinition: If the workflow runs a step definition without a prompt.
            PlanExists: If the plan exists with other inputs.
            TaskExists: If the task exists outside this plan or with other inputs.
        """
        plan = Plan.empty(command.id, hitl=command.hitl).with_task(command.id, ())
        compiled = None
        pin = None
        if command.workflow is not None:
            compiled = self.catalog.compile(command.workflow, command.params)
            if compiled.incomplete_steps:
                raise IncompleteStepDefinition(
                    compiled.ref.split("@")[0],
                    [(item.node, item.step_definition) for item in compiled.incomplete_steps],
                )
            pin = WorkflowPin(
                ref=compiled.ref,
                params=dict(compiled.params),
                instances=dict(compiled.instances),
            )
        task = Task.create(command.id, command.request, hitl=command.hitl, workflow=pin)
        if compiled is not None:
            task.compile(
                [d.to_spec() for d in compiled.steps],
                {k: g.to_gate() for k, g in compiled.gates.items()},
                exports=compiled.to_exports(),
            )
        async with self.uow.write(create=True) as repository:
            existing_plan = await repository.find_plan(plan.id)
            existing_task = await repository.find_task(task.id)
            if existing_plan is not None:
                if (
                    existing_plan.open
                    and existing_plan.hitl == plan.hitl
                    and task.id in existing_plan.tasks
                    and existing_task is not None
                    and task_inputs(existing_task) == task_inputs(task)
                ):
                    # Same settings: tasks added since do not make a repeat a conflict.
                    members: dict[str, Task] = {}
                    for member_id in existing_plan.tasks:
                        found = await repository.find_task(member_id)
                        if found is not None:
                            members[member_id] = found
                    return PlanDto.from_plan(existing_plan, members, "unchanged")
                raise PlanExists(f"Plan {plan.id!r} already exists with different inputs.")
            owner = await repository.plan_of(task.id)
            if owner is not None:
                raise TaskExists(f"Task {task.id!r} already belongs to plan {owner!r}.")
            if existing_task is not None:
                if task_inputs(existing_task) != task_inputs(task):
                    raise TaskExists(f"Task {task.id!r} already exists with different inputs.")
                task = existing_task  # written by an earlier, interrupted create
            else:
                if pin is not None:
                    # Pin before saving: a stale pin only freezes a version, a missing one
                    # would let the workflow change under a running task.
                    for ref in pin.refs():
                        self.catalog.pin(ref, task.id)
                await repository.save_task(task)
                await repository.log(task.id, transitions(None, task))
            await repository.save_plan(plan)
            return PlanDto.from_plan(plan, {task.id: task}, "saved")
