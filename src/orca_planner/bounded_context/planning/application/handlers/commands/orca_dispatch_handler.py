from dataclasses import dataclass
from uuid import uuid4

from orca_planner.bounded_context.planning.application.dtos.orca_defaults_dto import (
    OrcaDefaultsDto,
)
from orca_planner.bounded_context.planning.application.dtos.step_dto import DispatchDto
from orca_planner.bounded_context.planning.application.dtos.task_dto import TaskDto
from orca_planner.bounded_context.planning.application.handlers.commands.workflow_handler import (
    AttachDispatch,
    ReserveDispatch,
    WorkflowHandler,
)
from orca_planner.bounded_context.planning.application.handlers.queries.step_brief_handler import (
    StepBrief,
    StepBriefHandler,
)
from orca_planner.bounded_context.planning.application.ports.i_orca_workers import IOrcaWorkers
from orca_planner.bounded_context.planning.application.ports.read_repositories import (
    ITaskReadRepository,
)
from orca_planner.bounded_context.planning.domain.entities.worker_placement import (
    WorkerPlacement,
)
from orca_planner.exceptions.planning_errors import MissingOrcaRepo, WorkflowGate
from orca_planner.utils import FrozenObject


class Reconcile(FrozenObject):
    task_id: str
    step_id: str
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
    reader: ITaskReadRepository
    workers: IOrcaWorkers
    briefs: StepBriefHandler
    defaults: OrcaDefaultsDto = OrcaDefaultsDto()

    @staticmethod
    def saved_dispatch(snapshot: TaskDto, command: Reconcile) -> DispatchDto:
        step = snapshot.steps.get(command.step_id)
        if step and step.attempts:
            attempt = step.attempts[-1]
            if attempt.assignment == command.assignment and attempt.dispatch:
                return attempt.dispatch
        raise WorkflowGate("No matching Orca assignment in the saved task.")

    async def _worker_name(self, command: StartDispatch, marker: str) -> str:
        """The step's definition (else its ID) plus the marker's last four characters.

        The suffix keeps names unique when a step repeats or a task is retried.
        """
        snapshot = await self.reader.show(command.task_id)
        step = snapshot.steps.get(command.step_id)
        label = (
            step.spec.step_definition if step and step.spec.step_definition else command.step_id
        ).replace("/", "-")
        return f"{label}-{marker[-4:]}"

    async def handle(self, command: StartDispatch | Reconcile) -> TaskDto:
        if isinstance(command, StartDispatch):
            # Parsed and checked before any read or claim, so a bad request writes nothing.
            placement = WorkerPlacement.parse(command.placement or self.defaults.placement.value)
            # A child also takes the repo: Orca nests it under the coordinator across repos.
            repo = (
                (command.repo or self.defaults.repo) if placement.accepts_creation_flags else None
            )
            if placement.needs_repo and repo is None:
                raise MissingOrcaRepo(command.step_id)
            marker = f"orca-planner-{uuid4().hex}"
            intent = ReserveDispatch(
                step_id=command.step_id,
                assignment=command.assignment,
                marker=marker,
                name=await self._worker_name(command, marker),
                run=command.run,
                repo=repo,
                placement=placement,
                model=command.model,
                base=command.base or self.defaults.base,
                effort=command.effort,
                default=self.defaults.worker,
                allow_missing=command.allow_missing,
            )
            snapshot = await self.workflow.handle(command.task_id, intent)
        else:
            snapshot = await self.reader.show(command.task_id)
        dispatch = self.saved_dispatch(snapshot, command)
        if dispatch.dispatch_id:
            return snapshot
        if isinstance(command, StartDispatch) and snapshot.outcome == "saved":
            brief = await self.briefs.handle(
                StepBrief(task_id=command.task_id, step_id=command.step_id)
            )
            receipt = await self.workers.start(dispatch, brief)
        else:
            receipt = await self.workers.locate(dispatch)
        return await self.workflow.handle(
            command.task_id,
            AttachDispatch(
                step_id=command.step_id, assignment=command.assignment, **receipt.model_dump()
            ),
        )
