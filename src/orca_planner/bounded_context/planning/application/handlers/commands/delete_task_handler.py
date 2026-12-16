from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.deleted_task_dto import DeletedTaskDto
from orca_planner.bounded_context.planning.application.ports.i_evidence_archive import (
    IEvidenceArchive,
)
from orca_planner.bounded_context.planning.application.ports.i_workflows import (
    IWorkflowCatalog,
    ReleasedDto,
)
from orca_planner.bounded_context.planning.application.ports.transactions.i_planning_unit_of_work import (
    IPlanningUnitOfWork,
)
from orca_planner.exceptions.planning_errors import TaskInPlan, TaskUnfinished, UnknownTask
from orca_planner.utils import FrozenObject


class DeleteTask(FrozenObject):
    id: str
    force: bool = False
    # False reports what would go and changes nothing: the safe default.
    apply: bool = False


@dataclass
class DeleteTaskHandler:
    uow: IPlanningUnitOfWork
    catalog: IWorkflowCatalog
    archive: IEvidenceArchive

    async def handle(self, command: DeleteTask) -> DeletedTaskDto:
        async with self.uow.write() as repository:
            task = await repository.find_task(command.id)
            if task is None:
                raise UnknownTask(f"Task {command.id!r} does not exist.")
            # A task in a plan is never deleted, forced or not.
            plan_id = await repository.plan_of(command.id)
            if plan_id is not None:
                raise TaskInPlan(command.id, plan_id)
            if not task.finished and not command.force:
                raise TaskUnfinished(command.id, task.next_step)
            refs = task.workflow.refs() if task.workflow else ()
            if not command.apply:
                held = [self.catalog.holds(ref, command.id) for ref in refs]
                return DeletedTaskDto(
                    task_id=command.id,
                    evidence_files=self.archive.count(command.id),
                    pins=sum(h.pins for h in held),
                    runs=sum(h.runs for h in held),
                    outcome="planned",
                )
            released: list[ReleasedDto] = [self.catalog.release(ref, command.id) for ref in refs]
            files = self.archive.discard(command.id)
            # The record goes last: a crash before this leaves the task, and a repeat finishes.
            await repository.delete_task(command.id)
            return DeletedTaskDto(
                task_id=command.id,
                evidence_files=files,
                pins=sum(r.pins for r in released),
                runs=sum(r.runs for r in released),
                outcome="deleted",
            )
