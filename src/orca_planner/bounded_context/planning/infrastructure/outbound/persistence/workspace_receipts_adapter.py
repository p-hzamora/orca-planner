"""Coordinator workspace receipts kept as one JSON document per plan or program."""

import asyncio
import fcntl
import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import IO

from pydantic import ValidationError

from orca_planner.bounded_context.planning.application.dtos.workspace_receipt_dto import (
    SubjectKind,
    WorkspaceReceiptDto,
)
from orca_planner.bounded_context.planning.domain.entities.plan import PLAN_ID
from orca_planner.exceptions.planning_errors import StoreError


def _lock(path: Path) -> IO[str]:
    file = path.open("a")
    try:
        fcntl.flock(file.fileno(), fcntl.LOCK_EX)
    except BaseException:
        file.close()
        raise
    return file


class WorkspaceReceiptsAdapter:
    """Stores receipts under `<root>/workspaces/<kind>-<subject>.json`.

    Locks live next to that folder, as `<root>/.workspaces-<kind>-<subject>.lock`, so a start
    that fails before saving leaves nothing under `workspaces/`.

    Attributes:
        root: Resolved store root: the store folder (file backend) or its parent (sqlite).
        folder: Folder holding the receipts.
    """

    def __init__(self, root: Path) -> None:
        self.root: Path = root.resolve()
        self.folder: Path = self.root / "workspaces"

    @staticmethod
    def _valid(subject: str) -> bool:
        return PLAN_ID.fullmatch(subject) is not None

    def _document(self, kind: SubjectKind, subject: str) -> Path:
        return self.folder / f"{kind}-{subject}.json"

    async def _acquire(self, path: Path) -> IO[str]:
        # flock blocks, so wait for it off the event loop. If the wait is cancelled, the thread
        # still takes the lock later: close that handle as soon as it arrives.
        pending = asyncio.ensure_future(asyncio.to_thread(_lock, path))
        try:
            return await asyncio.shield(pending)
        except asyncio.CancelledError:
            pending.add_done_callback(
                lambda done: done.result().close() if not done.exception() else None
            )
            raise

    @asynccontextmanager
    async def exclusive(self, kind: SubjectKind, subject: str) -> AsyncIterator[None]:
        """Hold the exclusive lock of one plan or program for the duration of the block.

        Raises:
            StoreError: If the subject ID is invalid or the lock file cannot be opened.
        """
        if not self._valid(subject):
            raise StoreError(f"Cannot lock the workspace of {kind} {subject!r}: invalid ID.")
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            lock = await self._acquire(self.root / f".workspaces-{kind}-{subject}.lock")
        except OSError as error:
            raise StoreError(
                f"Cannot lock the workspace of {kind} {subject!r} at {self.root}: {error}"
            ) from error
        try:
            yield
        finally:
            lock.close()  # closing the descriptor releases the lock

    def find(self, kind: SubjectKind, subject: str) -> WorkspaceReceiptDto | None:
        """The stored receipt of the plan or program, or None when it has none.

        Raises:
            StoreError: If the receipt exists but cannot be read or is invalid.
        """
        if not self._valid(subject):
            return None
        path = self._document(kind, subject)
        try:
            content = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return None
        except OSError as error:
            raise StoreError(f"Cannot read the workspace receipt {path}: {error}") from error
        try:
            return WorkspaceReceiptDto.model_validate_json(content)
        except ValidationError as error:
            raise StoreError(f"The workspace receipt {path} is invalid: {error}") from error

    def programs(self) -> list[WorkspaceReceiptDto]:
        """Every stored program receipt, in subject order.

        Raises:
            StoreError: If a receipt exists but cannot be read or is invalid.
        """
        if not self.folder.is_dir():
            return []
        found = [
            self.find("program", path.stem.removeprefix("program-"))
            for path in sorted(self.folder.glob("program-*.json"))
        ]
        return [receipt for receipt in found if receipt is not None]

    def save(self, receipt: WorkspaceReceiptDto) -> WorkspaceReceiptDto:
        """Store the receipt atomically, never replacing one that exists.

        Returns:
            The stored receipt: the existing one when there is one (the first writer wins).

        Raises:
            StoreError: If the subject ID is invalid or the receipt cannot be written.
        """
        if not self._valid(receipt.subject):
            raise StoreError(
                f"Cannot save the workspace receipt of {receipt.kind} {receipt.subject!r}: "
                "invalid ID."
            )
        stored = self.find(receipt.kind, receipt.subject)
        if stored is not None:
            return stored
        path = self._document(receipt.kind, receipt.subject)
        created = not self.folder.is_dir()
        temp: Path | None = None
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            temp = self.folder / f".{receipt.kind}-{receipt.subject}.{secrets.token_hex(8)}.tmp"
            with temp.open("x", encoding="utf-8") as file:
                file.write(receipt.model_dump_json(indent=2) + "\n")
                file.flush()
                os.fsync(file.fileno())
            os.replace(temp, path)
            temp = None
        except OSError as error:
            raise StoreError(f"Cannot write the workspace receipt {path}: {error}") from error
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
                if created:
                    try:
                        self.folder.rmdir()
                    except OSError:
                        pass  # another receipt arrived meanwhile
        return receipt
