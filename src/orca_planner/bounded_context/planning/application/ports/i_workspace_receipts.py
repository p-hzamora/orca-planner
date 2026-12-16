from contextlib import AbstractAsyncContextManager
from typing import Protocol

from orca_planner.bounded_context.planning.application.dtos.workspace_receipt_dto import (
    SubjectKind,
    WorkspaceReceiptDto,
)


class IWorkspaceReceipts(Protocol):
    def exclusive(self, kind: SubjectKind, subject: str) -> AbstractAsyncContextManager[None]:
        """Hold the exclusive lock of one plan or program for the duration of the block.

        Callers that need both take the program's lock before the plan's.
        """
        ...

    def find(self, kind: SubjectKind, subject: str) -> WorkspaceReceiptDto | None:
        """The stored receipt of the plan or program, or None when it has none."""
        ...

    def programs(self) -> list[WorkspaceReceiptDto]:
        """Every stored program receipt, in subject order.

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
