from typing import Protocol

from orca_planner.bounded_context.planning.domain.entities.event import TaskEvent
from orca_planner.bounded_context.planning.domain.entities.task import Task


class ITaskRepository(Protocol):
    async def find_task(self, task_id: str) -> Task | None: ...

    async def save_task(self, task: Task) -> None: ...

    async def log(self, task_id: str, events: list[TaskEvent]) -> None:
        """Append to the task's transition log in the same transaction as its saves."""
        ...

    async def delete_task(self, task_id: str) -> None:
        """Remove the task record and its event log. An unknown ID is a no-op.

        Takes effect when the unit of work commits.
        """
        ...
