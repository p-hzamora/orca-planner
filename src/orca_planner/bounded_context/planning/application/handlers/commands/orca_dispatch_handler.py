from dataclasses import dataclass
from uuid import uuid4

from orca_planner.bounded_context.planning.application.dtos.orca_defaults_dto import (
    OrcaDefaultsDto,
)
from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto
from orca_planner.bounded_context.planning.application.dtos.task_dto import DispatchDto
from orca_planner.bounded_context.planning.application.handlers.commands.workflow_handler import (
    AttachDispatch,
    ReserveDispatch,
    WorkflowHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.task_brief_handler import (
    TaskBrief,
    TaskBriefHandler,
)
from orca_planner.bounded_context.planning.application.ports.i_orca_workers import IOrcaWorkers
from orca_planner.bounded_context.planning.application.ports.read_repositories import (
    IPlanReadRepository,
)
from orca_planner.bounded_context.planning.domain.entities.worker_placement import (
    WorkerPlacement,
)
from orca_planner.exceptions.planning_errors import MissingOrcaRepo, WorkflowGate
from orca_planner.utils import FrozenObject


class Reconcile(FrozenObject):
    plan_id: str
    key: str
    assignment: str


class StartDispatch(Reconcile):
    run: str
    repo: str | None
    model: str | None = None
    base: str | None
    effort: str | None = None
    placement: str | None = None
    allow_missing: bool = False


@dataclass
class OrcaDispatchHandler:
    workflow: WorkflowHandler
    reader: IPlanReadRepository
    workers: IOrcaWorkers
    briefs: TaskBriefHandler
    defaults: OrcaDefaultsDto = OrcaDefaultsDto()

    @staticmethod
    def saved_dispatch(snapshot: PlanDto, command: Reconcile) -> DispatchDto:
        task = snapshot.tasks.get(command.key)
        if task and task.attempts:
            attempt = task.attempts[-1]
            if attempt.assignment == command.assignment and attempt.dispatch:
                return attempt.dispatch
        raise WorkflowGate("No matching Orca assignment in the saved plan.")

    async def handle(self, command: StartDispatch | Reconcile) -> PlanDto:
        if isinstance(command, StartDispatch):
            # Parsed and checked before any read or claim, so a bad request writes nothing.
            placement = WorkerPlacement.parse(command.placement or self.defaults.placement.value)
            repo = (command.repo or self.defaults.repo) if placement.needs_repo else None
            if placement.needs_repo and repo is None:
                raise MissingOrcaRepo(command.key)
            intent = ReserveDispatch(
                key=command.key,
                assignment=command.assignment,
                marker=f"orca-planner-{uuid4().hex}",
                run=command.run,
                repo=repo,
                placement=placement,
                model=command.model,
                base=command.base or self.defaults.base,
                effort=command.effort,
                default=self.defaults.worker,
                allow_missing=command.allow_missing,
            )
            snapshot = await self.workflow.handle(command.plan_id, intent)
        else:
            snapshot = await self.reader.show(command.plan_id)
        dispatch = self.saved_dispatch(snapshot, command)
        if dispatch.dispatch_id:
            return snapshot
        if isinstance(command, StartDispatch) and snapshot.outcome == "saved":
            brief = await self.briefs.handle(
                TaskBrief(plan_id=command.plan_id, task_id=command.key)
            )
            receipt = await self.workers.start(dispatch, brief)
        else:
            receipt = await self.workers.locate(dispatch)
        return await self.workflow.handle(
            command.plan_id,
            AttachDispatch(key=command.key, assignment=command.assignment, **receipt.model_dump()),
        )
