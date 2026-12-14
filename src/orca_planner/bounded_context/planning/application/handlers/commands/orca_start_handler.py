"""Open one Orca coordinator workspace for a plan or a program, idempotently."""

from collections.abc import Callable
from contextlib import AsyncExitStack
from dataclasses import dataclass
from datetime import datetime

from orca_planner.bounded_context.planning.application.dtos.orca_defaults_dto import (
    OrcaDefaultsDto,
)
from orca_planner.bounded_context.planning.application.dtos.workspace_receipt_dto import (
    Backend,
    SubjectKind,
    WorkspaceReceiptDto,
)
from orca_planner.bounded_context.planning.application.ports.i_orca_workers import (
    IOrcaWorkers,
    WorkspaceRequest,
)
from orca_planner.bounded_context.planning.application.ports.i_workspace_receipts import (
    IWorkspaceReceipts,
)
from orca_planner.bounded_context.planning.application.ports.transactions.i_planning_unit_of_work import (
    IPlanningUnitOfWork,
)
from orca_planner.bounded_context.planning.domain.services.coordinator_prompt import (
    TEMPLATE_VERSION,
    render_coordinator_prompt,
)
from orca_planner.exceptions.planning_errors import (
    InvalidCoordinatorSettings,
    MissingCoordinatorAgent,
    MissingCoordinatorRepo,
    UnknownPlan,
    UnknownProgram,
    WorkflowGate,
)
from orca_planner.utils import FrozenObject


class StartWorkspace(FrozenObject):
    kind: SubjectKind
    subject: str
    store: str  # absolute, resolved by the composition root
    project: str  # absolute
    backend: Backend


class _Subject(FrozenObject):
    """What the store says about the subject, read before any lock is taken."""

    program: str | None = None  # for a plan: the program it belongs to
    members: tuple[str, ...] = ()  # for a program: its plans


@dataclass
class OrcaStartHandler:
    """Start the coordinator workspace of a plan or program at most once.

    Order: exists, locks, gates, find, resolve, open, save. A stored receipt is returned
    without calling Orca or reading the config, and a receipt is saved only after Orca
    opened the workspace, so a failed start leaves nothing behind.
    """

    uow: IPlanningUnitOfWork
    workers: IOrcaWorkers
    receipts: IWorkspaceReceipts
    clock: Callable[[], datetime]
    defaults: OrcaDefaultsDto = OrcaDefaultsDto()

    async def handle(self, command: StartWorkspace) -> WorkspaceReceiptDto:
        """Return the receipt of the subject's workspace, opening it when there is none.

        Raises:
            UnknownPlan: If the plan does not exist.
            UnknownProgram: If the program does not exist.
            WorkflowGate: If the start would give a plan a second coordinator.
            MissingCoordinatorAgent: If no coordinator agent is configured.
            InvalidCoordinatorSettings: If a coordinator effort is set without a model.
            MissingCoordinatorRepo: If no Orca repo is configured.
            OrcaUnavailable: If Orca cannot open the workspace; nothing is saved.
        """
        found = await self._subject(command)
        async with AsyncExitStack() as locks:
            if command.kind == "program":
                await locks.enter_async_context(self.receipts.exclusive("program", command.subject))
            else:
                if found.program is not None:
                    await locks.enter_async_context(
                        self.receipts.exclusive("program", found.program)
                    )
                await locks.enter_async_context(self.receipts.exclusive("plan", command.subject))
            self._gate(command, found)
            existing = self.receipts.find(command.kind, command.subject)
            if existing is not None:
                return existing
            return await self._open(command)

    async def _subject(self, command: StartWorkspace) -> _Subject:
        """Check the subject exists and read its membership, then release the store."""
        if command.kind == "plan":
            async with self.uow.write() as repository:
                if await repository.find(command.subject) is None:
                    raise UnknownPlan(f"Plan {command.subject!r} does not exist.")
                program = await repository.program_of(command.subject)
            return _Subject(program=program.id if program is not None else None)
        try:
            async with self.uow.write() as repository:
                found = await repository.find_program(command.subject)
        except UnknownPlan as error:
            raise UnknownProgram(f"Program {command.subject!r} does not exist.") from error
        if found is None:
            raise UnknownProgram(f"Program {command.subject!r} does not exist.")
        return _Subject(members=found.order())

    def _gate(self, command: StartWorkspace, found: _Subject) -> None:
        """Refuse a start that would put a second coordinator on any plan."""
        if command.kind == "plan":
            pid = found.program
            if pid is not None and self.receipts.find("program", pid) is not None:
                raise WorkflowGate(
                    f"Plan {command.subject!r} belongs to program {pid!r}, which already has "
                    f"the workspace 'program-{pid}'. Drive the plan from that coordinator."
                )
            return
        for plan_id in found.members:
            if self.receipts.find("plan", plan_id) is not None:
                raise WorkflowGate(
                    f"Plan {plan_id!r} already has its own coordinator workspace "
                    f"'plan-{plan_id}'; a program start would give it a second coordinator."
                )

    async def _open(self, command: StartWorkspace) -> WorkspaceReceiptDto:
        """Resolve the coordinator, open the workspace, then save the receipt."""
        coordinator = self.defaults.coordinator
        if coordinator.agent is None:
            raise MissingCoordinatorAgent(command.subject, command.kind)
        if self.defaults.coordinator_effort and not coordinator.model:
            raise InvalidCoordinatorSettings(
                "A coordinator effort needs a model: set coordinator_model under [orca]."
            )
        repo = self.defaults.repo
        if repo is None:
            raise MissingCoordinatorRepo(command.subject, command.kind)
        name = f"{command.kind}-{command.subject}"
        prompt = render_coordinator_prompt(
            command.kind, command.subject, command.store, command.project, command.backend
        )
        opened = await self.workers.open_workspace(
            WorkspaceRequest(
                name=name,
                repo=repo,
                base=self.defaults.base,
                agent=coordinator.agent,
                effort=coordinator.effort,
                model=coordinator.model,
                prompt=prompt,
            )
        )
        return self.receipts.save(
            WorkspaceReceiptDto(
                kind=command.kind,
                subject=command.subject,
                name=name,
                worktree=opened.worktree,
                terminal=opened.terminal,
                store=command.store,
                project=command.project,
                backend=command.backend,
                agent=coordinator.agent,
                effort=coordinator.effort,
                model=coordinator.model,
                repo=repo,
                launched=not opened.reused,
                template=TEMPLATE_VERSION,
                created_at=self.clock().isoformat(timespec="seconds"),
            )
        )
