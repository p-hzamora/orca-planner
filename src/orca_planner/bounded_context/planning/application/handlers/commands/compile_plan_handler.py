from dataclasses import dataclass
from pathlib import Path

from orca_planner.bounded_context.planning.application.dtos.plan_dto import (
    PlanDto,
    PlanSpecDto,
)
from orca_planner.bounded_context.planning.application.handlers.commands.member_task import (
    build_member,
    task_inputs,
)
from orca_planner.bounded_context.planning.application.ports.i_plan_parser import IPlanParser
from orca_planner.bounded_context.planning.application.ports.i_workflows import IWorkflowCatalog
from orca_planner.bounded_context.planning.application.ports.transactions.i_planning_unit_of_work import (
    IPlanningUnitOfWork,
)
from orca_planner.bounded_context.planning.domain.entities.plan import Plan, PlanIssue
from orca_planner.bounded_context.planning.domain.entities.task import Task
from orca_planner.bounded_context.planning.domain.services.plan_readiness import (
    check_link_outputs,
)
from orca_planner.bounded_context.planning.domain.services.transitions import transitions
from orca_planner.exceptions.planning_errors import InvalidPlan, PlanExists, TaskExists


@dataclass(frozen=True)
class CompilePlan:
    text: str  # the plan file's contents
    base: Path  # the plan file's directory; relative request paths resolve against it


@dataclass
class CompilePlanHandler:
    uow: IPlanningUnitOfWork
    catalog: IWorkflowCatalog
    parser: IPlanParser

    async def handle(self, command: CompilePlan) -> PlanDto:
        """Parse the plan file, build every task and save all of them with the plan.

        Raises:
            InvalidPlanFile: If the file is malformed (raised by the parser).
            InvalidPlan: If the structure, a link output or a task is invalid.
            PlanExists: If the plan exists with other inputs.
            TaskExists: If a task belongs to another plan or exists with other inputs.
        """
        spec = self.parser.parse(command.text, command.base)
        task_ids = [t.id for t in spec.tasks]
        links = [link.to_link() for link in spec.links]
        if structural := Plan.check(task_ids, links):
            raise self._invalid(spec, structural)
        plan = Plan.create(spec.id, hitl=spec.hitl, tasks=task_ids, links=links)

        issues: list[PlanIssue] = []
        unsupplied: list[PlanIssue] = []
        tasks: dict[str, Task] = {}
        for item in spec.tasks:
            built = build_member(
                self.catalog,
                item.id,
                item.request,
                item.workflow,
                item.params,
                hitl=spec.hitl,
                imports=plan.imports_of(item.id),
            )
            issues.extend(built.issues)
            unsupplied.extend(built.unsupplied)
            if built.task is not None:
                tasks[item.id] = built.task
        linked = check_link_outputs(plan, tasks)
        issues.extend(linked or unsupplied)
        if issues:
            raise self._invalid(spec, issues)

        async with self.uow.write(create=True) as repository:
            existing = await repository.find_plan(plan.id)
            if existing is not None:
                stored = {tid: await repository.find_task(tid) for tid in plan.tasks}
                if existing.same_as(plan) and all(
                    (found := stored[tid]) is not None and task_inputs(found) == task_inputs(task)
                    for tid, task in tasks.items()
                ):
                    return PlanDto.from_plan(
                        existing,
                        {tid: found for tid, found in stored.items() if found is not None},
                        "unchanged",
                    )
                raise PlanExists(f"Plan {plan.id!r} already exists with different inputs.")
            collisions: list[PlanIssue] = []
            current: dict[str, Task] = {}
            created: list[Task] = []
            for tid, task in tasks.items():
                owner = await repository.plan_of(tid)
                found = await repository.find_task(tid)
                if owner is not None:
                    collisions.append(
                        PlanIssue(
                            message=f"task {tid!r} already belongs to plan {owner!r}", task=tid
                        )
                    )
                elif found is None:
                    created.append(task)
                    current[tid] = task
                elif task_inputs(found) != task_inputs(task):
                    collisions.append(
                        PlanIssue(
                            message=f"task {tid!r} already exists with different inputs", task=tid
                        )
                    )
                else:
                    current[tid] = found  # adopted: written by an earlier, interrupted compile
            if collisions:
                raise self._exists(spec, collisions)
            for task in created:
                assert task.workflow is not None
                # Pin before saving: a stale pin only freezes a version, a missing one would
                # let the workflow change under a running task.
                for ref in task.workflow.refs():
                    self.catalog.pin(ref, task.id)
                await repository.save_task(task)
                await repository.log(task.id, transitions(None, task))
            await repository.save_plan(plan)
            return PlanDto.from_plan(plan, current, "saved")

    @classmethod
    def _exists(cls, spec: PlanSpecDto, issues: list[PlanIssue]) -> TaskExists:
        """A `task_exists` error that lists every clashing task, with its plan file line."""
        invalid = cls._invalid(spec, issues)
        return TaskExists(
            str(invalid).replace("plan error(s)", "task error(s)"), dict(invalid.metadata)
        )

    @staticmethod
    def _invalid(spec: PlanSpecDto, issues: list[PlanIssue]) -> InvalidPlan:
        lines = {t.id: t.line for t in spec.tasks}
        errors = []
        for issue in issues:
            error = issue.as_error()
            if issue.output is not None:
                error["line"] = next(
                    (
                        link.line
                        for link in spec.links
                        if issue.output in link.outputs
                        and issue.task in (link.from_task, link.to_task)
                    ),
                    None,
                )
            if error["line"] is None and issue.task is not None:
                error["line"] = lines.get(issue.task)
            errors.append(error)
        return InvalidPlan.of(errors)
