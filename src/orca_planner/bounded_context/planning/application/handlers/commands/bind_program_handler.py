"""Record the Orca workspace that already coordinates a program."""

from collections.abc import Callable
from contextlib import AsyncExitStack
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePosixPath

from orca_planner.bounded_context.planning.application.dtos.workspace_receipt_dto import (
    Backend,
    WorkspaceReceiptDto,
)
from orca_planner.bounded_context.planning.application.ports.i_workspace_receipts import (
    IWorkspaceReceipts,
)
from orca_planner.bounded_context.planning.application.ports.transactions.i_planning_unit_of_work import (
    IPlanningUnitOfWork,
)
from orca_planner.exceptions.planning_errors import (
    ProgramBound,
    UnknownPlan,
    UnknownProgram,
    WorkflowGate,
    WorkspaceBound,
)
from orca_planner.utils import FrozenObject

# `template` of a receipt that was bound, not started: no coordinator prompt was rendered.
BOUND_TEMPLATE = "bound"


class BindProgram(FrozenObject):
    program_id: str
    workspace: str  # Orca worktree ID or absolute path, as given
    store: str  # absolute, resolved by the composition root
    project: str  # absolute
    backend: Backend


@dataclass
class BindProgramHandler:
    """Bind a program to a workspace Orca already opened, at most once.

    The receipt is the one `orca start --program` saves, so a later start returns it and never
    opens a second workspace. Nothing here calls Orca.
    """

    uow: IPlanningUnitOfWork
    receipts: IWorkspaceReceipts
    clock: Callable[[], datetime]

    async def handle(self, command: BindProgram) -> WorkspaceReceiptDto:
        """Save the receipt of the program's workspace, or return the one already saved.

        Raises:
            UnknownProgram: If the program does not exist.
            ProgramBound: If the program is bound to a different workspace.
            WorkspaceBound: If another program is bound to the workspace.
            WorkflowGate: If a plan of the program has its own coordinator workspace.
        """
        try:
            async with self.uow.write() as repository:
                program = await repository.find_program(command.program_id)
        except UnknownPlan as error:  # no store yet: no program either
            raise UnknownProgram(f"Program {command.program_id!r} does not exist.") from error
        if program is None:
            raise UnknownProgram(f"Program {command.program_id!r} does not exist.")
        async with AsyncExitStack() as locks:
            await locks.enter_async_context(self.receipts.exclusive("program", program.id))
            existing = self.receipts.find("program", program.id)
            if existing is not None:
                if existing.worktree == command.workspace:
                    return existing
                raise ProgramBound(
                    f"Program {program.id!r} is already bound to workspace "
                    f"{existing.worktree!r} ({existing.name}).",
                    {"program": program.id, "workspace": existing.worktree},
                )
            for other in self.receipts.programs():
                if other.worktree == command.workspace and other.subject != program.id:
                    raise WorkspaceBound(
                        f"Workspace {command.workspace!r} already coordinates program "
                        f"{other.subject!r}; a workspace coordinates one program.",
                        {"workspace": command.workspace, "program": other.subject},
                    )
            for plan_id in program.plans:
                if self.receipts.find("plan", plan_id) is not None:
                    raise WorkflowGate(
                        f"Plan {plan_id!r} already has its own coordinator workspace "
                        f"'plan-{plan_id}'; binding the program would give it a second "
                        "coordinator."
                    )
            name = (
                PurePosixPath(command.workspace).name
                if command.workspace.startswith("/")
                else command.workspace
            )
            return self.receipts.save(
                WorkspaceReceiptDto(
                    kind="program",
                    subject=program.id,
                    name=name,
                    worktree=command.workspace,
                    store=command.store,
                    project=command.project,
                    backend=command.backend,
                    launched=False,
                    template=BOUND_TEMPLATE,
                    created_at=self.clock().isoformat(timespec="seconds"),
                )
            )
