from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.deleted_plan_dto import DeletedPlanDto
from orca_planner.bounded_context.planning.application.ports.i_evidence_archive import (
    IEvidenceArchive,
)
from orca_planner.bounded_context.planning.application.ports.i_workflows import (
    IWorkflowCatalog,
    ReleasedDto,
)
from orca_planner.bounded_context.planning.application.ports.i_workspace_receipts import (
    IWorkspaceReceipts,
)
from orca_planner.bounded_context.planning.application.ports.transactions.i_planning_unit_of_work import (
    IPlanningUnitOfWork,
)
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.bounded_context.planning.domain.entities.task import Task
from orca_planner.bounded_context.planning.domain.repositories.i_planning_repository import (
    IPlanningRepository,
)
from orca_planner.bounded_context.planning.domain.services.plan_deletion import PlanDeletion
from orca_planner.exceptions.planning_errors import UnknownPlan, UnknownTask
from orca_planner.utils import FrozenObject


class DeletePlan(FrozenObject):
    id: str
    force: bool = False
    # False reports what would go and changes nothing: the safe default.
    apply: bool = False


@dataclass
class DeletePlanHandler:
    """Delete a plan together with its member tasks, their evidence and pins, and its receipt.

    This handler is a named exception to "one aggregate per transaction", like `plan compile`
    and `task create`: the Plan is the deletion boundary and its member Tasks are removed by
    ID in the same unit of work, because no event mechanism exists to drive a follow-up.

    External effects (pins, evidence, receipt) are not transactional. They are idempotent
    and ordered so that repeating the same command after a failed commit finishes the job:
    every refusal is checked first, the plan record goes last, and a repeat finds the
    tasks and the plan still there and removes what remains.
    """

    uow: IPlanningUnitOfWork
    catalog: IWorkflowCatalog
    archive: IEvidenceArchive
    receipts: IWorkspaceReceipts

    async def handle(self, command: DeletePlan) -> DeletedPlanDto:
        """Delete the plan, or report what deleting it would remove.

        Raises:
            UnknownPlan: If the plan does not exist.
            PlanStepActive: If a step of the plan is claimed (even with `force`).
            PlanUnfinished: If a task is unfinished and `force` is false.
            PlanFinished: If every task is finished and `force` is false.
            PlanBoundToWorkspace: If the plan has a workspace and `force` is false.
        """
        try:
            async with self.uow.write() as repository:
                plan = await repository.find_plan(command.id)
                if plan is None:
                    raise UnknownPlan(f"Plan {command.id!r} does not exist.")
                tasks = await self._members(repository, plan)
                receipt = self.receipts.find(plan.id)
                PlanDeletion.check(
                    plan,
                    tasks,
                    workspace=None if receipt is None else receipt.worktree,
                    force=command.force,
                )
                if not command.apply:
                    return self._planned(plan, tasks, receipt is not None)
                # The receipts lock is taken inside the store write, never the reverse.
                async with self.receipts.exclusive(plan.id):
                    receipt = self.receipts.find(plan.id)
                    PlanDeletion.check(
                        plan,
                        tasks,
                        workspace=None if receipt is None else receipt.worktree,
                        force=command.force,
                    )
                    return await self._delete(repository, plan, tasks, receipt is not None)
        except UnknownTask as error:  # no store yet: no plan either
            raise UnknownPlan(f"Plan {command.id!r} does not exist.") from error

    @staticmethod
    async def _members(repository: IPlanningRepository, plan: Plan) -> dict[str, Task]:
        """The member tasks that exist; one missing after an interrupted delete is skipped."""
        tasks: dict[str, Task] = {}
        for task_id in plan.tasks:
            task = await repository.find_task(task_id)
            if task is not None:
                tasks[task_id] = task
        return tasks

    def _planned(self, plan: Plan, tasks: dict[str, Task], receipt: bool) -> DeletedPlanDto:
        held = [self.catalog.holds(ref, task.id) for task in tasks.values() for ref in _refs(task)]
        return DeletedPlanDto(
            plan_id=plan.id,
            tasks=len(tasks),
            links=len(plan.links),
            evidence_files=sum(self.archive.count(task_id) for task_id in tasks),
            pins=sum(h.pins for h in held),
            runs=sum(h.runs for h in held),
            receipt=receipt,
            outcome="planned",
        )

    async def _delete(
        self,
        repository: IPlanningRepository,
        plan: Plan,
        tasks: dict[str, Task],
        receipt: bool,
    ) -> DeletedPlanDto:
        released: list[ReleasedDto] = [
            self.catalog.release(ref, task.id) for task in tasks.values() for ref in _refs(task)
        ]
        files = sum(self.archive.discard(task_id) for task_id in tasks)
        if receipt:
            self.receipts.remove(plan.id)
        for task_id in tasks:
            await repository.delete_task(task_id)
        # The plan goes last: a crash before this leaves the plan, and a repeat finishes.
        await repository.delete_plan(plan.id)
        return DeletedPlanDto(
            plan_id=plan.id,
            tasks=len(tasks),
            links=len(plan.links),
            evidence_files=files,
            pins=sum(r.pins for r in released),
            runs=sum(r.runs for r in released),
            receipt=receipt,
            outcome="deleted",
        )


def _refs(task: Task) -> tuple[str, ...]:
    return task.workflow.refs() if task.workflow else ()
