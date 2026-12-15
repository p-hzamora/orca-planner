"""Use cases that start, await and collect the Orca worker that reads an image."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from orca_planner.bounded_context.workflow.application.dtos.image_read_dto import ReadOutcomeDto
from orca_planner.bounded_context.workflow.application.mappers.image_import_mappers import (
    to_read_outcome_dto,
)
from orca_planner.bounded_context.workflow.application.ports.i_reader_workers import (
    IReaderWorkers,
    ReaderConfig,
    ReaderPoll,
    ReaderRequest,
    ReadJob,
)
from orca_planner.bounded_context.workflow.domain.entities.diagram_image import DiagramImage
from orca_planner.bounded_context.workflow.domain.value_objects.read_handle import ReadHandle
from orca_planner.bounded_context.workflow.domain.value_objects.read_status import ReadStatus
from orca_planner.exceptions.workflow_errors import VisionWorkerFailed, VisionWorkerTimeout

DEFAULT_READ_TIMEOUT_SECONDS = 300.0
DEFAULT_POLL_INTERVAL_SECONDS = 2.0

_DEFAULT_FAILURE = "The Orca worker could not read the image."


@dataclass(frozen=True)
class StartImageRead:
    image: DiagramImage
    name: str
    workflow_id: str | None
    dry_run: bool
    rasterised: bool = False


@dataclass(frozen=True)
class AwaitImageRead:
    handle: ReadHandle
    timeout_seconds: float = DEFAULT_READ_TIMEOUT_SECONDS


@dataclass(frozen=True)
class GetImageReadResult:
    handle: ReadHandle


class ImageReadService:
    """Runs one image read through the Orca workers port."""

    def __init__(
        self,
        workers: IReaderWorkers,
        config: ReaderConfig | Callable[[], ReaderConfig],
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        poll_interval: float = DEFAULT_POLL_INTERVAL_SECONDS,
    ) -> None:
        self.workers = workers
        self._config = config
        self.sleep = sleep
        self.monotonic = monotonic
        self.poll_interval = poll_interval

    @property
    def config(self) -> ReaderConfig:
        """The reader configuration; a callable is resolved on each use."""
        return self._config() if callable(self._config) else self._config

    async def start(self, command: StartImageRead) -> ReadOutcomeDto:
        """Start a worker on the image.

        Raises:
            VisionUnavailable: When no worker can be started.
        """
        config = self.config
        job = ReadJob(
            name=command.name,
            workflow_id=command.workflow_id,
            dry_run=command.dry_run,
            model=config.model,
            rasterised=command.rasterised,
        )
        handle = await self.workers.start(ReaderRequest(command.image, job, config))
        return to_read_outcome_dto(
            handle,
            ReaderPoll(status=ReadStatus.RUNNING, job=job, mermaid=None, failure=None, reason=None),
        )

    async def wait(self, command: AwaitImageRead) -> ReadOutcomeDto:
        """Poll until the worker is done, then release it, however the wait ends.

        Raises:
            VisionWorkerFailed: When the worker reports a failure.
            VisionWorkerTimeout: When it does not finish within the timeout.
        """
        deadline = self.monotonic() + command.timeout_seconds
        try:
            while True:
                poll = await self.workers.poll(command.handle)
                match poll.status:
                    case ReadStatus.DONE:
                        return to_read_outcome_dto(command.handle, poll)
                    case ReadStatus.FAILED:
                        raise _failed(command.handle, poll)
                    case ReadStatus.RUNNING:
                        pass
                if self.monotonic() >= deadline:
                    raise VisionWorkerTimeout(command.timeout_seconds, command.handle.value)
                await self.sleep(self.poll_interval)
        finally:
            await self.workers.release(command.handle)

    async def result(self, command: GetImageReadResult) -> ReadOutcomeDto:
        """Poll once. A finished read is released.

        Raises:
            VisionWorkerFailed: When the worker failed or the handle is unknown.
        """
        poll = await self.workers.poll(command.handle)
        if poll.status is ReadStatus.RUNNING:
            return to_read_outcome_dto(command.handle, poll)
        await self.workers.release(command.handle)
        if poll.status is ReadStatus.FAILED:
            raise _failed(command.handle, poll)
        return to_read_outcome_dto(command.handle, poll)


def _failed(handle: ReadHandle, poll: ReaderPoll) -> VisionWorkerFailed:
    return VisionWorkerFailed(
        poll.failure or _DEFAULT_FAILURE, poll.reason or "worker_reported", handle.value
    )
