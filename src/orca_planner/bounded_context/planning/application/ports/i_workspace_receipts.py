from contextlib import AbstractAsyncContextManager
from typing import Protocol

from orca_planner.bounded_context.planning.application.dtos.workspace_receipt_dto import (
    WorkspaceReceiptDto,
)


class IWorkspaceReceipts(Protocol):
    def exclusive(self, plan_id: str) -> AbstractAsyncContextManager[None]:
        """Hold the exclusive lock of one plan's receipt for the duration of the block."""
        ...

    def find(self, plan_id: str) -> WorkspaceReceiptDto | None:
        """The stored receipt of the plan, or None when it has none."""
        ...

    def plans(self) -> list[WorkspaceReceiptDto]:
        """Every stored plan receipt, in plan order.

        Raises:
            StoreError: If a receipt exists but cannot be read or is invalid.
        """
        ...

    def save(self, receipt: WorkspaceReceiptDto) -> WorkspaceReceiptDto:
        """Store the receipt atomically, never replacing one that exists.

        When a receipt already exists, the stored one is returned: the first writer wins.

        Raises:
            StoreError: If the receipt cannot be written.
        """
        ...

    def remove(self, plan_id: str) -> bool:
        """Delete the plan's receipt; the caller holds `exclusive`. Idempotent.

        Returns:
            True when a receipt existed and was removed, False when there was none.

        Raises:
            StoreError: If the receipt cannot be removed.
        """
        ...
