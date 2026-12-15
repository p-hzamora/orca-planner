"""Outbound port: Orca workers that read a picture of a flowchart in the background."""

from dataclasses import dataclass
from typing import Literal, Protocol

from orca_planner.bounded_context.workflow.domain.entities.diagram_image import DiagramImage
from orca_planner.bounded_context.workflow.domain.value_objects.read_handle import ReadHandle
from orca_planner.bounded_context.workflow.domain.value_objects.read_status import ReadStatus
from orca_planner.bounded_context.workflow.domain.value_objects.reader_placement import (
    ReaderPlacement,
)


@dataclass(frozen=True, slots=True)
class ReadJob:
    """What the caller needs again when the read is done."""

    name: str
    workflow_id: str | None
    dry_run: bool
    model: str
    rasterised: bool


@dataclass(frozen=True, slots=True)
class ReaderConfig:
    """Which worker reads, and where it runs."""

    model: str
    agent: str
    placement: ReaderPlacement
    repo: str | None


@dataclass(frozen=True, slots=True)
class ReaderRequest:
    image: DiagramImage
    job: ReadJob
    config: ReaderConfig


@dataclass(frozen=True, slots=True)
class ReaderPoll:
    status: ReadStatus
    job: ReadJob | None
    mermaid: str | None
    failure: str | None
    reason: Literal["worker_reported", "unknown_handle"] | None


class IReaderWorkers(Protocol):
    async def start(self, request: ReaderRequest) -> ReadHandle:
        """Start a worker on the image.

        Raises:
            VisionUnavailable: With reason ``orca_unavailable`` when no worker can be started.
        """
        ...

    async def poll(self, handle: ReadHandle) -> ReaderPoll:
        """The state of a read. An unknown handle is FAILED with reason ``unknown_handle``; it
        never raises."""
        ...

    async def release(self, handle: ReadHandle) -> None:
        """Free what the read holds. Best effort, idempotent, never raises, and never removes
        a worker's `current` worktree."""
        ...
