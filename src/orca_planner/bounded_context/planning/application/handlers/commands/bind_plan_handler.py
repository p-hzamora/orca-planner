"""Record the Orca workspace that already coordinates a plan."""

from collections.abc import Callable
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
    PlanBound,
    UnknownPlan,
    UnknownTask,
    WorkspaceBound,
)
from orca_planner.utils import FrozenObject

# `template` of a receipt that was bound, not started: no coordinator prompt was rendered.
BOUND_TEMPLATE = "bound"


class BindPlan(FrozenObject):
    plan_id: str
    workspace: str  # Orca worktree ID or absolute path, as given
    store: str  # absolute, resolved by the composition root
    project: str  # absolute
    backend: Backend


@dataclass
class BindPlanHandler:
    """Bind a plan to a workspace Orca already opened, at most once.

    The receipt is the one `orca start` saves, so a later start returns it and never opens a
    second workspace. Nothing here calls Orca.
    """

    uow: IPlanningUnitOfWork
    receipts: IWorkspaceReceipts
    clock: Callable[[], datetime]

    async def handle(self, command: BindPlan) -> WorkspaceReceiptDto:
        """Save the receipt of the plan's workspace, or return the one already saved.

        Raises:
            UnknownPlan: If the plan does not exist.
            PlanBound: If the plan is bound to a different workspace.
            WorkspaceBound: If another plan is bound to the workspace.
        """
        try:
            async with self.uow.write() as repository:
                plan = await repository.find_plan(command.plan_id)
        except UnknownTask as error:  # no store yet: no plan either
            raise UnknownPlan(f"Plan {command.plan_id!r} does not exist.") from error
        if plan is None:
            raise UnknownPlan(f"Plan {command.plan_id!r} does not exist.")
        async with self.receipts.exclusive(plan.id):
            existing = self.receipts.find(plan.id)
            if existing is not None:
                if existing.worktree == command.workspace:
                    return existing
                raise PlanBound(
                    f"Plan {plan.id!r} is already bound to workspace "
                    f"{existing.worktree!r} ({existing.name}).",
                    {"plan": plan.id, "workspace": existing.worktree},
                )
            for other in self.receipts.plans():
                if other.worktree == command.workspace and other.plan_id != plan.id:
                    raise WorkspaceBound(
                        f"Workspace {command.workspace!r} already coordinates plan "
                        f"{other.plan_id!r}; a workspace coordinates one plan.",
                        {"workspace": command.workspace, "plan": other.plan_id},
                    )
            location = command.workspace.partition("::")[2] or command.workspace
            name = PurePosixPath(location).name if location.startswith("/") else command.workspace
            return self.receipts.save(
                WorkspaceReceiptDto(
                    plan_id=plan.id,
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
