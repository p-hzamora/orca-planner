from copy import deepcopy
from dataclasses import dataclass, field
from typing import Protocol

from orca_planner.bounded_context.planning.application.dtos.harness_dto import HarnessDto
from orca_planner.bounded_context.planning.application.dtos.step_dto import (
    EvidenceDto,
    StepSpecDto,
    WorkerPreferenceDto,
)
from orca_planner.bounded_context.planning.application.dtos.task_dto import TaskDto
from orca_planner.bounded_context.planning.application.handlers.commands.keep_conclusion import (
    MemoryKeeper,
)
from orca_planner.bounded_context.planning.application.ports.i_evidence_archive import (
    IEvidenceArchive,
)
from orca_planner.bounded_context.planning.application.ports.i_installed_capabilities import (
    IInstalledCapabilities,
)
from orca_planner.bounded_context.planning.application.ports.i_workflows import (
    IWorkflowCatalog,
    RunDto,
)
from orca_planner.bounded_context.planning.application.ports.transactions.i_planning_unit_of_work import (
    IPlanningUnitOfWork,
)
from orca_planner.bounded_context.planning.domain.entities.event import TaskEvent
from orca_planner.bounded_context.planning.domain.entities.gate import Gate
from orca_planner.bounded_context.planning.domain.entities.step import Dispatch, Evidence
from orca_planner.bounded_context.planning.domain.entities.task import Task, WorkflowPin
from orca_planner.bounded_context.planning.domain.entities.worker_placement import (
    WorkerPlacement,
)
from orca_planner.bounded_context.planning.domain.repositories.i_planning_repository import (
    IPlanningRepository,
)
from orca_planner.bounded_context.planning.domain.services.plan_readiness import (
    cross_blockers,
)
from orca_planner.bounded_context.planning.domain.services.transitions import transitions
from orca_planner.exceptions.planning_errors import (
    InvalidPlan,
    MissingRequirements,
    UnknownPlan,
    UnknownTask,
    WorkflowGate,
)
from orca_planner.utils import FrozenObject


class WorkflowCommand(Protocol):
    def apply(self, task: Task) -> bool: ...


class PutStep(FrozenObject):
    spec: StepSpecDto

    def apply(self, task: Task) -> bool:
        return task.put(self.spec.to_spec())


class SplitStep(FrozenObject):
    step_id: str
    children: tuple[StepSpecDto, ...]
    reason: str

    def apply(self, task: Task) -> bool:
        specs = [d.to_spec() for d in self.children]
        return task.split(self.step_id, specs, self.reason)


class SealTask(FrozenObject):
    def apply(self, task: Task) -> bool:
        return task.seal()


class CompileHarness(FrozenObject):
    harness: HarnessDto

    def apply(self, task: Task) -> bool:
        specs = [d.to_spec() for d in self.harness.steps.values()]
        gates: dict[str, Gate] = {}
        for key, node in self.harness.nodes.items():
            if node.kind == "decision" or node.kind == "approval":
                gates[key] = Gate(
                    kind=node.kind,
                    requires=node.requires,
                    branches=node.branches,
                    label=node.label,
                )
        return task.compile(specs, gates)


class ResolveDecision(FrozenObject):
    key: str
    branch: str
    reason: str | None = None

    def apply(self, task: Task) -> bool:
        return task.resolve(self.key, self.branch, self.reason)


class ClaimStep(FrozenObject):
    step_id: str
    assignment: str
    worker: str
    allow_missing: bool = False

    def apply(self, task: Task) -> bool:
        return task.claim(self.step_id, self.assignment, self.worker)


class CompleteStep(FrozenObject):
    step_id: str
    assignment: str
    evidence: EvidenceDto

    def apply(self, task: Task) -> bool:
        return task.complete(self.step_id, self.assignment, Evidence(**self.evidence.model_dump()))


class FailStep(FrozenObject):
    step_id: str
    assignment: str
    reason: str

    def apply(self, task: Task) -> bool:
        return task.fail(self.step_id, self.assignment, self.reason)


class RetryStep(FrozenObject):
    step_id: str
    assignment: str

    def apply(self, task: Task) -> bool:
        return task.retry(self.step_id, self.assignment)


class ReserveDispatch(FrozenObject):
    step_id: str
    assignment: str
    marker: str
    name: str
    run: str
    repo: str | None
    placement: WorkerPlacement
    model: str | None = None
    base: str | None
    effort: str | None = None
    default: WorkerPreferenceDto | None = None
    allow_missing: bool = False

    def apply(self, task: Task) -> bool:
        # Resolved before the claim, so a step without a model writes nothing.
        default = self.default.to_preference() if self.default else None
        worker, effort = task.step(self.step_id).spec.dispatch_worker(
            self.model, self.effort, default
        )
        return task.reserve_dispatch(
            self.step_id,
            self.assignment,
            Dispatch(
                marker=self.marker,
                name=self.name,
                run=self.run,
                repo=self.repo,
                agent=worker.agent,
                model=worker.id,
                base=self.base,
                effort=effort,
                placement=self.placement,
            ),
        )


class AttachDispatch(FrozenObject):
    step_id: str
    assignment: str
    remote_task: str
    dispatch_id: str
    workspace: str

    def apply(self, task: Task) -> bool:
        return task.attach_dispatch(
            self.step_id, self.assignment, self.remote_task, self.dispatch_id, self.workspace
        )


def _cause(command: WorkflowCommand) -> str | None:
    """The node a command addressed, for the transition log."""
    if isinstance(command, ResolveDecision):
        return command.key
    return getattr(command, "step_id", None)


@dataclass
class WorkflowHandler:
    uow: IPlanningUnitOfWork
    catalog: IWorkflowCatalog | None = None
    memory: MemoryKeeper | None = None
    archive: IEvidenceArchive | None = None
    installed: IInstalledCapabilities = field(kw_only=True)

    async def handle(self, task_id: str, command: WorkflowCommand) -> TaskDto:
        if self.archive is not None and isinstance(command, CompleteStep):
            outputs = self.archive.keep(
                task_id, command.step_id, command.assignment, dict(command.evidence.outputs)
            )
            evidence = command.evidence.model_copy(update={"outputs": outputs})
            command = command.model_copy(update={"evidence": evidence})
        if isinstance(command, ClaimStep | ReserveDispatch) and not command.allow_missing:
            await self._probe(task_id, command.step_id)
        async with self.uow.write() as repository:
            task = await repository.find_task(task_id)
            if task is None:
                raise UnknownTask(f"Task {task_id!r} does not exist.")
            plan_id = await repository.plan_of(task_id)
            if plan_id is None:
                raise UnknownPlan(f"Task {task_id!r} belongs to no plan.")
            before = deepcopy(task)
            if not command.apply(task):
                return TaskDto.from_task(task, "unchanged", plan_id=plan_id)
            if isinstance(command, ClaimStep | ReserveDispatch):
                await self._check_plan(repository, task.id, command.step_id, before)
                if not command.allow_missing:
                    self._check_requirements(task, command.step_id)
            await repository.save_task(task)
            await repository.log(task.id, transitions(before, task, _cause(command)))
        # After the commit, so a run is never recorded for a change that was not saved.
        if self.catalog is not None and task.workflow is not None and task.finished:
            self._record_runs(self.catalog, task, task.workflow)
        warnings: list[str] = []
        if (
            self.memory is not None
            and isinstance(command, CompleteStep)
            and task.steps[command.step_id].spec.step_definition_id == "conclude"
        ):
            warnings = self.memory.keep(task, command.step_id)
            if warnings:
                async with self.uow.write() as repository:
                    events = [TaskEvent(kind="warning", detail={"message": w}) for w in warnings]
                    await repository.log(task.id, events)
        return TaskDto.from_task(task, "saved", tuple(warnings), plan_id=plan_id)

    async def _probe(self, task_id: str, step_id: str) -> None:
        """Ask what is installed before the write lock is held; the answer is cached, so the
        check inside the transaction does not wait for the probe. Saves nothing."""
        async with self.uow.write() as repository:
            task = await repository.find_task(task_id)
        if task is None or (step := task.steps.get(step_id)) is None or step.status != "pending":
            return
        self.installed.missing(step.spec.skills, step.spec.agents)

    def _check_requirements(self, task: Task, step_id: str) -> None:
        spec = task.steps[step_id].spec
        missing = self.installed.missing(spec.skills, spec.agents)
        if missing.skills or missing.agents:
            raise MissingRequirements(step_id, missing.skills, missing.agents)

    @staticmethod
    def _record_runs(catalog: IWorkflowCatalog, task: Task, pin: WorkflowPin) -> None:
        """One run per distinct workflow version, aggregated over its instances."""
        if not pin.instances:
            run = RunDto(
                task_id=task.id,
                finished=True,
                verified=task.verified,
                failed_attempts=task.failed_attempts,
            )
            catalog.record_run(pin.ref, run)
            return
        for ref in pin.refs():
            paths = [p for p, r in pin.instances.items() if r == ref]
            run = RunDto(
                task_id=task.id,
                finished=all(task.finished_in(p) for p in paths),
                verified=any(task.verified_in(p) for p in paths),
                failed_attempts=sum(task.failed_attempts_in(p) for p in paths),
            )
            catalog.record_run(ref, run)

    @staticmethod
    async def _check_plan(
        repository: IPlanningRepository, task_id: str, step_id: str, before: Task
    ) -> None:
        """Refuse a fresh claim whose step waits for another task of its plan.

        `before` is the task as read: only pending steps are evaluated, and a replayed claim
        never gets here. `cross_blockers` holds every held step, with an empty list for one
        held by an unsealed `after-task` producer, so membership decides, not truthiness.
        """
        plan_id = await repository.plan_of(task_id)
        if plan_id is None:
            return
        plan = await repository.find_plan(plan_id)
        if plan is None:
            raise InvalidPlan(f"Task {task_id!r} belongs to the missing plan {plan_id!r}.")
        tasks: dict[str, Task] = {}
        for other_id in plan.tasks:
            if other_id == task_id:
                tasks[other_id] = before
            elif (other := await repository.find_task(other_id)) is None:
                raise InvalidPlan(f"Plan {plan.id!r} lists the missing task {other_id!r}.")
            else:
                tasks[other_id] = other
        held = cross_blockers(plan, tasks)
        ref = f"{task_id}:{step_id}"
        if ref in held:
            raise WorkflowGate(
                f"Step {step_id!r} is waiting on {list(held[ref])} in plan {plan.id!r}.",
                {"waiting_for": list(held[ref]), "plan": plan.id},
            )
