from copy import deepcopy
from dataclasses import dataclass, field
from typing import Protocol

from orca_planner.bounded_context.planning.application.dtos.harness_dto import HarnessDto
from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto
from orca_planner.bounded_context.planning.application.dtos.task_dto import (
    DefinitionDto,
    EvidenceDto,
    WorkerPreferenceDto,
)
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
from orca_planner.bounded_context.planning.domain.entities.event import PlanEvent
from orca_planner.bounded_context.planning.domain.entities.gate import Gate
from orca_planner.bounded_context.planning.domain.entities.plan import Plan, WorkflowPin
from orca_planner.bounded_context.planning.domain.entities.task import (
    Dispatch,
    Evidence,
)
from orca_planner.bounded_context.planning.domain.entities.worker_placement import (
    WorkerPlacement,
)
from orca_planner.bounded_context.planning.domain.repositories.i_planning_repository import (
    IPlanningRepository,
)
from orca_planner.bounded_context.planning.domain.services.program_readiness import (
    cross_blockers_of,
)
from orca_planner.bounded_context.planning.domain.services.transitions import transitions
from orca_planner.exceptions.planning_errors import (
    InvalidPlan,
    MissingRequirements,
    UnknownPlan,
    WorkflowGate,
)
from orca_planner.utils import FrozenObject


class WorkflowCommand(Protocol):
    def apply(self, plan: Plan) -> bool: ...


class PutTask(FrozenObject):
    definition: DefinitionDto

    def apply(self, plan: Plan) -> bool:
        return plan.put(self.definition.definition())


class SplitTask(FrozenObject):
    key: str
    children: tuple[DefinitionDto, ...]
    reason: str

    def apply(self, plan: Plan) -> bool:
        definitions = [d.definition() for d in self.children]
        return plan.split(self.key, definitions, self.reason)


class SealPlan(FrozenObject):
    def apply(self, plan: Plan) -> bool:
        return plan.seal()


class CompileHarness(FrozenObject):
    harness: HarnessDto

    def apply(self, plan: Plan) -> bool:
        definitions = [d.definition() for d in self.harness.tasks.values()]
        gates: dict[str, Gate] = {}
        for key, node in self.harness.nodes.items():
            if node.kind == "decision" or node.kind == "approval":
                gates[key] = Gate(
                    kind=node.kind,
                    requires=node.requires,
                    branches=node.branches,
                    label=node.label,
                )
        return plan.compile(definitions, gates)


class ResolveDecision(FrozenObject):
    key: str
    branch: str
    reason: str | None = None

    def apply(self, plan: Plan) -> bool:
        return plan.resolve(self.key, self.branch, self.reason)


@dataclass
class WorkflowHandler:
    uow: IPlanningUnitOfWork
    catalog: IWorkflowCatalog | None = None
    memory: MemoryKeeper | None = None
    archive: IEvidenceArchive | None = None
    installed: IInstalledCapabilities = field(kw_only=True)

    async def handle(self, plan_id: str, command: WorkflowCommand) -> PlanDto:
        if self.archive is not None and isinstance(command, CompleteTask):
            outputs = self.archive.keep(
                plan_id, command.key, command.assignment, dict(command.evidence.outputs)
            )
            evidence = command.evidence.model_copy(update={"outputs": outputs})
            command = command.model_copy(update={"evidence": evidence})
        if isinstance(command, ClaimTask | ReserveDispatch) and not command.allow_missing:
            await self._probe(plan_id, command.key)
        async with self.uow.write() as repository:
            plan = await repository.find(plan_id)
            if plan is None:
                raise UnknownPlan(f"Plan {plan_id!r} does not exist.")
            before = deepcopy(plan)
            if not command.apply(plan):
                return PlanDto.from_plan(plan, "unchanged")
            if isinstance(command, ClaimTask | ReserveDispatch):
                await self._check_program(repository, plan.id, command.key, before)
                if not command.allow_missing:
                    self._check_requirements(plan, command.key)
            await repository.save(plan)
            await repository.log(plan.id, transitions(before, plan, getattr(command, "key", None)))
        # After the commit, so a run is never recorded for a change that was not saved.
        if self.catalog is not None and plan.workflow is not None and plan.finished:
            self._record_runs(self.catalog, plan, plan.workflow)
        warnings: list[str] = []
        if (
            self.memory is not None
            and isinstance(command, CompleteTask)
            and plan.tasks[command.key].definition.step_id == "conclude"
        ):
            warnings = self.memory.keep(plan, command.key)
            if warnings:
                async with self.uow.write() as repository:
                    events = [PlanEvent(kind="warning", detail={"message": w}) for w in warnings]
                    await repository.log(plan.id, events)
        return PlanDto.from_plan(plan, "saved", tuple(warnings))

    async def _probe(self, plan_id: str, key: str) -> None:
        """Ask what is installed before the write lock is held; the answer is cached, so the
        check inside the transaction does not wait for the probe. Saves nothing."""
        async with self.uow.write() as repository:
            plan = await repository.find(plan_id)
        if plan is None or (task := plan.tasks.get(key)) is None or task.status != "pending":
            return
        self.installed.missing(task.definition.skills, task.definition.agents)

    def _check_requirements(self, plan: Plan, key: str) -> None:
        definition = plan.tasks[key].definition
        missing = self.installed.missing(definition.skills, definition.agents)
        if missing.skills or missing.agents:
            raise MissingRequirements(key, missing.skills, missing.agents)

    @staticmethod
    def _record_runs(catalog: IWorkflowCatalog, plan: Plan, pin: WorkflowPin) -> None:
        """One run per distinct workflow version, aggregated over its instances."""
        if not pin.instances:
            run = RunDto(
                plan_id=plan.id,
                finished=True,
                verified=plan.verified,
                failed_attempts=plan.failed_attempts,
            )
            catalog.record_run(pin.ref, run)
            return
        for ref in pin.refs():
            paths = [p for p, r in pin.instances.items() if r == ref]
            run = RunDto(
                plan_id=plan.id,
                finished=all(plan.finished_in(p) for p in paths),
                verified=any(plan.verified_in(p) for p in paths),
                failed_attempts=sum(plan.failed_attempts_in(p) for p in paths),
            )
            catalog.record_run(ref, run)

    @staticmethod
    async def _check_program(
        repository: IPlanningRepository, plan_id: str, key: str, before: Plan
    ) -> None:
        """Refuse a fresh claim whose task waits for another plan of its program.

        `before` is the plan as read: only pending tasks are evaluated, and a replayed claim
        never gets here.
        """
        program = await repository.program_of(plan_id)
        if program is None:
            return
        plans: dict[str, Plan] = {}
        for other_id in program.plans:
            if other_id == plan_id:
                plans[other_id] = before
            elif (other := await repository.find(other_id)) is None:
                raise InvalidPlan(f"Program {program.id!r} lists the missing plan {other_id!r}.")
            else:
                plans[other_id] = other
        if blockers := cross_blockers_of(program, plans, plan_id, key):
            raise WorkflowGate(
                f"Task {key!r} is waiting on {list(blockers)} in program {program.id!r}.",
                {"waiting_for": list(blockers), "program": program.id},
            )


class ClaimTask(FrozenObject):
    key: str
    assignment: str
    worker: str
    allow_missing: bool = False

    def apply(self, plan: Plan) -> bool:
        return plan.claim(self.key, self.assignment, self.worker)


class CompleteTask(FrozenObject):
    key: str
    assignment: str
    evidence: EvidenceDto

    def apply(self, plan: Plan) -> bool:
        return plan.complete(self.key, self.assignment, Evidence(**self.evidence.model_dump()))


class FailTask(FrozenObject):
    key: str
    assignment: str
    reason: str

    def apply(self, plan: Plan) -> bool:
        return plan.fail(self.key, self.assignment, self.reason)


class RetryTask(FrozenObject):
    key: str
    assignment: str

    def apply(self, plan: Plan) -> bool:
        return plan.retry(self.key, self.assignment)


class ReserveDispatch(FrozenObject):
    key: str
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

    def apply(self, plan: Plan) -> bool:
        # Resolved before the claim, so a task without a model writes nothing.
        default = self.default.to_preference() if self.default else None
        worker, effort = plan.task(self.key).definition.dispatch_worker(
            self.model, self.effort, default
        )
        return plan.reserve_dispatch(
            self.key,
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
    key: str
    assignment: str
    remote_task: str
    dispatch_id: str
    workspace: str

    def apply(self, plan: Plan) -> bool:
        return plan.attach_dispatch(
            self.key, self.assignment, self.remote_task, self.dispatch_id, self.workspace
        )
