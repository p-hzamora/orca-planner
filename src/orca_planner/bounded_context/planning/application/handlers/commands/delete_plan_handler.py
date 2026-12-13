from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.deleted_plan_dto import DeletedPlanDto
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
from orca_planner.exceptions.planning_errors import PlanInProgram, PlanUnfinished, UnknownPlan
from orca_planner.utils import FrozenObject


class DeletePlan(FrozenObject):
    id: str
    force: bool = False
    # False reports what would go and changes nothing: the safe default.
    apply: bool = False


@dataclass
class DeletePlanHandler:
    uow: IPlanningUnitOfWork
    catalog: IWorkflowCatalog
    archive: IEvidenceArchive

    async def handle(self, command: DeletePlan) -> DeletedPlanDto:
        async with self.uow.write() as repository:
            plan = await repository.find(command.id)
            if plan is None:
                raise UnknownPlan(f"Plan {command.id!r} does not exist.")
            program = await repository.program_of(command.id)
            if program is not None:
                raise PlanInProgram(command.id, program.id)
            if not plan.finished and not command.force:
                raise PlanUnfinished(command.id, plan.next_step)
            refs = plan.workflow.refs() if plan.workflow else ()
            if not command.apply:
                held = [self.catalog.holds(ref, command.id) for ref in refs]
                return DeletedPlanDto(
                    plan_id=command.id,
                    evidence_files=self.archive.count(command.id),
                    pins=sum(h.pins for h in held),
                    runs=sum(h.runs for h in held),
                    outcome="planned",
                )
            released: list[ReleasedDto] = [self.catalog.release(ref, command.id) for ref in refs]
            files = self.archive.discard(command.id)
            # The record goes last: a crash before this leaves the plan, and a repeat finishes.
            await repository.delete(command.id)
            return DeletedPlanDto(
                plan_id=command.id,
                evidence_files=files,
                pins=sum(r.pins for r in released),
                runs=sum(r.runs for r in released),
                outcome="deleted",
            )
