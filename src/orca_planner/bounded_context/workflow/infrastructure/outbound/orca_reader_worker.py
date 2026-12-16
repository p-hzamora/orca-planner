"""Reads an image with an Orca worker; job state lives in a temporary folder.

The folder holds the image copy, the files the worker writes and ``job.json``. A handle is
``rd-`` and the 8 characters ``mkdtemp`` added to the folder name. Folders older than an hour
are swept on every start, so a read nobody collects does not leak for ever.
"""

import json
import re
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Final

from orca_planner.bounded_context.workflow.application.ports.i_reader_workers import (
    ReaderPoll,
    ReaderRequest,
    ReadJob,
)
from orca_planner.bounded_context.workflow.domain.services.reader_brief import build
from orca_planner.bounded_context.workflow.domain.value_objects.read_handle import ReadHandle
from orca_planner.bounded_context.workflow.domain.value_objects.read_status import ReadStatus
from orca_planner.bounded_context.workflow.domain.value_objects.reader_placement import (
    ReaderPlacement,
)
from orca_planner.exceptions.orca_errors import OrcaCommandFailed
from orca_planner.exceptions.workflow_errors import VisionUnavailable
from orca_planner.shared.orca.placement import OrcaPlacement
from orca_planner.shared.orca.worker_start import WorkerStartSpec, create_run, start_worker
from orca_planner.shared.orca.worktree import remove_worktree

DIR_PREFIX: Final = "orca-planner-read-"
HANDLE_PREFIX: Final = "rd-"
STALE_SECONDS: Final = 3600
_HANDLE = re.compile(r"^rd-[a-z0-9_]{8}$")
_UNKNOWN = "No read is running under this handle; it may have finished, expired or never existed."


def to_orca_placement(placement: ReaderPlacement) -> OrcaPlacement:
    """The shared kernel's placement for a reader placement."""
    return OrcaPlacement(placement.value)


class OrcaReaderWorkerAdapter:
    """Implements IReaderWorkers with one supervised Orca worker per read."""

    async def start(self, request: ReaderRequest) -> ReadHandle:
        self._sweep()
        folder = Path(tempfile.mkdtemp(prefix=DIR_PREFIX))
        suffix = folder.name.removeprefix(DIR_PREFIX)
        try:
            image = folder / f"image.{request.image.format.value}"
            image.write_bytes(request.image.data)
            brief = build(
                str(image),
                str(folder / "diagram.mmd"),
                str(folder / "done"),
                str(folder / "failed.txt"),
                request.job.workflow_id,
            )
            run = await create_run(f"orca-planner image read {suffix}")
            started = await start_worker(
                WorkerStartSpec(
                    run=run,
                    title=f"orca-planner-reader-{suffix}",
                    placement=to_orca_placement(request.config.placement),
                    repo=request.config.repo,
                    agent=request.config.agent,
                    model=request.config.model,
                ),
                brief.text,
            )
            job: dict[str, Any] = {
                "name": request.job.name,
                "workflow_id": request.job.workflow_id,
                "dry_run": request.job.dry_run,
                "model": request.job.model,
                "rasterised": request.job.rasterised,
                "placement": request.config.placement.value,
                "workspace": started.workspace,
            }
            (folder / "job.json").write_text(json.dumps(job), encoding="utf-8")
        except OrcaCommandFailed as error:
            shutil.rmtree(folder, ignore_errors=True)
            raise VisionUnavailable(error.message, "orca_unavailable", None) from error
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return ReadHandle(f"{HANDLE_PREFIX}{suffix}")

    async def poll(self, handle: ReadHandle) -> ReaderPoll:
        folder = self._folder(handle)
        if folder is None:
            return ReaderPoll(
                status=ReadStatus.FAILED,
                job=None,
                mermaid=None,
                failure=_UNKNOWN,
                reason="unknown_handle",
            )
        job = self._job(folder)
        failed = folder / "failed.txt"
        if failed.is_file():
            return ReaderPoll(
                status=ReadStatus.FAILED,
                job=job,
                mermaid=None,
                failure=failed.read_text(encoding="utf-8", errors="replace").strip()
                or "The Orca worker reported a failure.",
                reason="worker_reported",
            )
        mermaid = folder / "diagram.mmd"
        if (folder / "done").exists() and mermaid.is_file():
            return ReaderPoll(
                status=ReadStatus.DONE,
                job=job,
                mermaid=mermaid.read_text(encoding="utf-8", errors="replace"),
                failure=None,
                reason=None,
            )
        return ReaderPoll(
            status=ReadStatus.RUNNING, job=job, mermaid=None, failure=None, reason=None
        )

    async def release(self, handle: ReadHandle) -> None:
        folder = self._folder(handle)
        if folder is None:
            return
        try:
            data = self._load(folder)
            placement = ReaderPlacement(str(data.get("placement", "current")))
            workspace = data.get("workspace")
            if placement.opens_worktree and isinstance(workspace, str) and workspace:
                try:
                    await remove_worktree(workspace)
                except Exception:  # best effort: a worktree left behind is not worth a failure
                    pass
        except Exception:  # best effort, never raises
            pass
        shutil.rmtree(folder, ignore_errors=True)

    @staticmethod
    def _folder(handle: ReadHandle) -> Path | None:
        """The job folder of a handle, when the handle is ours and the folder is under the
        temporary directory."""
        if not _HANDLE.fullmatch(handle.value):
            return None
        root = Path(tempfile.gettempdir()).resolve()
        folder = (root / f"{DIR_PREFIX}{handle.value.removeprefix(HANDLE_PREFIX)}").resolve()
        if folder.parent != root or not folder.is_dir():
            return None
        return folder

    @staticmethod
    def _load(folder: Path) -> dict[str, Any]:
        try:
            data = json.loads((folder / "job.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _job(self, folder: Path) -> ReadJob | None:
        data = self._load(folder)
        try:
            return ReadJob(
                name=str(data["name"]),
                workflow_id=data["workflow_id"] if isinstance(data["workflow_id"], str) else None,
                dry_run=bool(data["dry_run"]),
                model=str(data["model"]),
                rasterised=bool(data["rasterised"]),
            )
        except KeyError:
            return None

    @staticmethod
    def _sweep() -> None:
        """Remove job folders nobody collected within an hour."""
        root = Path(tempfile.gettempdir())
        cutoff = time.time() - STALE_SECONDS
        try:
            entries = list(root.glob(f"{DIR_PREFIX}*"))
        except OSError:
            return
        for entry in entries:
            try:
                if entry.is_dir() and entry.stat().st_mtime < cutoff:
                    shutil.rmtree(entry, ignore_errors=True)
            except OSError:
                continue
