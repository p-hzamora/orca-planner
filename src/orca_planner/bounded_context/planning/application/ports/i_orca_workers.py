from typing import Protocol

from orca_planner.bounded_context.planning.application.dtos.brief_dto import BriefDto
from orca_planner.bounded_context.planning.application.dtos.task_dto import DispatchDto
from orca_planner.utils import FrozenObject


class WorkerReceipt(FrozenObject):
    remote_task: str
    dispatch_id: str
    workspace: str


class IOrcaWorkers(Protocol):
    async def start(self, dispatch: DispatchDto, brief: BriefDto) -> WorkerReceipt: ...

    async def locate(self, dispatch: DispatchDto) -> WorkerReceipt: ...
