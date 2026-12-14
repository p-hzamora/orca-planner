from typing import Protocol

from orca_planner.bounded_context.planning.application.dtos.brief_dto import BriefDto
from orca_planner.bounded_context.planning.application.dtos.task_dto import DispatchDto
from orca_planner.utils import FrozenObject


class WorkerReceipt(FrozenObject):
    remote_task: str
    dispatch_id: str
    workspace: str


class WorkspaceRequest(FrozenObject):
    name: str
    repo: str
    base: str | None
    agent: str
    effort: str | None
    model: str | None
    prompt: str


class OpenedWorkspace(FrozenObject):
    worktree: str
    terminal: str | None = None
    reused: bool = False


class IOrcaWorkers(Protocol):
    async def start(self, dispatch: DispatchDto, brief: BriefDto) -> WorkerReceipt: ...

    async def locate(self, dispatch: DispatchDto) -> WorkerReceipt: ...

    async def open_workspace(self, request: WorkspaceRequest) -> OpenedWorkspace:
        """Open the named workspace, idempotent by name.

        Returns the existing worktree (reused=True) or creates it and launches the agent. The
        agent is launched only in the call that creates the worktree, never on one that already
        exists.

        Raises:
            OrcaUnavailable: On any Orca failure.
        """
        ...
