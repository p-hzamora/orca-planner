from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.event_dto import EventLogDto
from orca_planner.bounded_context.planning.application.ports.read_repositories.i_task_read_repository import (
    ITaskReadRepository,
)


@dataclass(frozen=True)
class TaskEvents:
    id: str


@dataclass
class TaskEventsHandler:
    repository: ITaskReadRepository

    async def handle(self, query: TaskEvents) -> EventLogDto:
        return EventLogDto(task_id=query.id, events=await self.repository.events(query.id))
