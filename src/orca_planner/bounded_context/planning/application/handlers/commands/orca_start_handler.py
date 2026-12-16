"""Open one Orca coordinator workspace for a plan, idempotently."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from orca_planner.bounded_context.planning.application.dtos.orca_defaults_dto import (
    OrcaDefaultsDto,
)
from orca_planner.bounded_context.planning.application.dtos.workspace_receipt_dto import (
    Backend,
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
    MissingCoordinatorModel,
    MissingCoordinatorRepo,
    UnknownPlan,
    UnknownTask,
)
from orca_planner.utils import FrozenObject


class StartWorkspace(FrozenObject):
    plan_id: str
    store: str  # absolute, resolved by the composition root
    project: str  # absolute
    backend: Backend


@dataclass
class OrcaStartHandler:
    """Start the coordinator workspace of a plan at most once.

    Order: exists, lock, find, resolve, open, save. A stored receipt is returned unchanged
    without calling Orca or reading the config, and a receipt is saved only after Orca
    opened the workspace, so a failed start leaves nothing behind.
    """

    uow: IPlanningUnitOfWork
    workers: IOrcaWorkers
    receipts: IWorkspaceReceipts
    clock: Callable[[], datetime]
    defaults: OrcaDefaultsDto = OrcaDefaultsDto()

    async def handle(self, command: StartWorkspace) -> WorkspaceReceiptDto:
        """Return the receipt of the plan's workspace, opening it when there is none.

        Raises:
            UnknownPlan: If the plan does not exist.
            MissingCoordinatorModel: If no coordinator model is configured.
            MissingCoordinatorRepo: If no Orca repo is configured.
            UnknownWorkerModel: If the configured model has no known agent prefix.
            OrcaUnavailable: If Orca cannot open the workspace; nothing is saved.
        """
        await self._require_plan(command.plan_id)
        async with self.receipts.exclusive(command.plan_id):
            existing = self.receipts.find(command.plan_id)
            if existing is not None:
                return existing
            return await self._open(command)

    async def _require_plan(self, plan_id: str) -> None:
        """Check the plan exists, then release the store."""
        try:
            async with self.uow.write() as repository:
                found = await repository.find_plan(plan_id)
        except UnknownTask as error:  # no store yet: no plan either
            raise UnknownPlan(f"Plan {plan_id!r} does not exist.") from error
        if found is None:
            raise UnknownPlan(f"Plan {plan_id!r} does not exist.")

    async def _open(self, command: StartWorkspace) -> WorkspaceReceiptDto:
        """Resolve the coordinator, open the workspace, then save the receipt."""
        coordinator = self.defaults.coordinator
        if coordinator.model is None or coordinator.agent is None:
            raise MissingCoordinatorModel(command.plan_id)
        repo = self.defaults.repo
        if repo is None:
            raise MissingCoordinatorRepo(command.plan_id)
        name = f"plan-{command.plan_id}"
        prompt = render_coordinator_prompt(
            command.plan_id, command.store, command.project, command.backend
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
                plan_id=command.plan_id,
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
