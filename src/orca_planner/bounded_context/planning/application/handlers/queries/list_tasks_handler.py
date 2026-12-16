from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.task_dto import TaskListDto
from orca_planner.bounded_context.planning.application.ports.read_repositories import (
    ITaskReadRepository,
)


@dataclass(frozen=True)
class ListTasks:
    pass


@dataclass
class ListTasksHandler:
    repository: ITaskReadRepository

    async def handle(self, query: ListTasks) -> TaskListDto:
        return TaskListDto(tasks=await self.repository.summaries())
