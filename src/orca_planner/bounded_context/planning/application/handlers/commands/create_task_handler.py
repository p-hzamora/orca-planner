import dataclasses
from collections.abc import Mapping
from dataclasses import dataclass, field

from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto
from orca_planner.bounded_context.planning.application.handlers.commands.member_task import (
    build_member,
    task_inputs,
)
from orca_planner.bounded_context.planning.application.ports.i_workflows import IWorkflowCatalog
from orca_planner.bounded_context.planning.application.ports.transactions.i_planning_unit_of_work import (
    IPlanningUnitOfWork,
)
from orca_planner.bounded_context.planning.application.projections.plan_diagram import (
    PlanDiagramGenerator,
)
from orca_planner.bounded_context.planning.domain.entities.link import Link
from orca_planner.bounded_context.planning.domain.entities.plan import Plan, PlanIssue
from orca_planner.bounded_context.planning.domain.entities.task import Task
from orca_planner.bounded_context.planning.domain.services.plan_readiness import (
    check_link_outputs,
)
from orca_planner.bounded_context.planning.domain.services.transitions import transitions
from orca_planner.exceptions.planning_errors import (
    InvalidPlan,
    PlanSealed,
    TaskExists,
    UnknownPlan,
    UnknownTask,
)


@dataclass(frozen=True)
class CreateTask:
    plan_id: str
    task_id: str
    request: str  # the request text, already read from its file
    workflow: str | None = None  # NAME or NAME@VERSION; None leaves the task to decompose by hand
    params: Mapping[str, str] = field(default_factory=dict)
    takes: tuple[tuple[str, str], ...] = ()  # (producing task, output)


def _invalid(issues: list[PlanIssue]) -> InvalidPlan:
    return InvalidPlan.of([issue.as_error() for issue in issues])


@dataclass
class CreateTaskHandler:
    uow: IPlanningUnitOfWork
    catalog: IWorkflowCatalog
    diagram: PlanDiagramGenerator

    @staticmethod
    def _require_open(plan: Plan) -> None:
        if not plan.open:
            raise PlanSealed(
                f"Plan {plan.id!r} was compiled from a file; tasks cannot be added to it."
            )

    async def handle(self, command: CreateTask) -> PlanDto:
        """Create the task (see `_create`) and draw the plan's links, as `plan show` does."""
        dto = await self._create(command)
        return dataclasses.replace(dto, mermaid=self.diagram.generate(dto).mermaid)

    async def _create(self, command: CreateTask) -> PlanDto:
        """Create a task, add it to an open plan and record the links into it.

        The task copies `hitl` from the plan. The checks are `compile`'s: links name tasks of
        the plan, producers declare the outputs, a step of the consumer takes each one, and
        without a human in the loop no decision may stay open. Nothing is saved when any
        check fails.

        Raises:
            UnknownPlan: If the plan does not exist.
            PlanSealed: If the plan was compiled from a file.
            InvalidPlan: If any check fails; `metadata.errors` lists every issue.
            TaskExists: If the task exists with other inputs or belongs to another plan.
        """
        # Several `takes` of one producer fold into one link listing every output.
        merged: dict[str, list[str]] = {}
        for producer, output in command.takes:
            merged.setdefault(producer, []).append(output)
        links = tuple(
            Link(from_task=producer, to_task=command.task_id, outputs=tuple(dict.fromkeys(outs)))
            for producer, outs in merged.items()
        )
        try:
            async with self.uow.write() as repository:
                plan = await repository.find_plan(command.plan_id)
        except UnknownTask as error:  # no store yet: no plan either
            raise UnknownPlan(f"Plan {command.plan_id!r} does not exist.") from error
        if plan is None:
            raise UnknownPlan(f"Plan {command.plan_id!r} does not exist.")
        self._require_open(plan)
        # Validates the structure before anything is built: unknown producers, duplicates.
        imports = (
            plan.imports_of(command.task_id)
            if command.task_id in plan.tasks
            else plan.with_task(command.task_id, links).imports_of(command.task_id)
        )
        built = build_member(
            self.catalog,
            command.task_id,
            command.request,
            command.workflow,
            command.params,
            hitl=plan.hitl,
            imports=imports,
        )

        async with self.uow.write() as repository:
            # Read again inside the transaction that writes: another create may have landed.
            plan = await repository.find_plan(command.plan_id)
            if plan is None:
                raise UnknownPlan(f"Plan {command.plan_id!r} does not exist.")
            self._require_open(plan)
            members: dict[str, Task] = {}
            for member_id in plan.tasks:
                found = await repository.find_task(member_id)
                if found is not None:
                    members[member_id] = found
            existing = await repository.find_task(command.task_id)
            if command.task_id in plan.tasks:
                if (
                    built.task is not None
                    and existing is not None
                    and task_inputs(existing) == task_inputs(built.task)
                    and set(plan.links_into(command.task_id)) == set(links)
                ):
                    return PlanDto.from_plan(plan, members, "unchanged")
                raise TaskExists(
                    f"Task {command.task_id!r} is already in plan {plan.id!r} "
                    "with different inputs."
                )
            updated: Plan = plan.with_task(command.task_id, links)
            built_tasks = {**members, **({command.task_id: built.task} if built.task else {})}
            linked = check_link_outputs(updated, built_tasks)
            # Inputs the task lacks are often the symptom of a link naming the wrong output.
            if issues := [*built.issues, *linked] or built.unsupplied:
                raise _invalid(issues)
            assert built.task is not None  # no issue was raised, so the task was built
            task = built.task
            owner = await repository.plan_of(task.id)
            if owner is not None:
                raise TaskExists(f"Task {task.id!r} already belongs to plan {owner!r}.")
            if existing is not None:
                if task_inputs(existing) != task_inputs(task):
                    raise TaskExists(f"Task {task.id!r} already exists with different inputs.")
                task = existing  # written by an earlier, interrupted create
            else:
                if task.workflow is not None:
                    # Pin before saving: a stale pin only freezes a version, a missing one
                    # would let the workflow change under a running task.
                    for ref in task.workflow.refs():
                        self.catalog.pin(ref, task.id)
                await repository.save_task(task)
                await repository.log(task.id, transitions(None, task))
            await repository.save_plan(updated)
            return PlanDto.from_plan(updated, {**members, task.id: task}, "saved")
