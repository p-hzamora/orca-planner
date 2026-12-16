from typing import Protocol

from orca_planner.bounded_context.planning.application.dtos.brief_dto import (
    BriefDto,
    DecisionBriefDto,
)
from orca_planner.bounded_context.planning.application.dtos.event_dto import EventDto
from orca_planner.bounded_context.planning.application.dtos.task_dto import (
    TaskDto,
    TaskSummaryDto,
)


class ITaskReadRepository(Protocol):
    async def show(self, task_id: str) -> TaskDto: ...

    async def summaries(self) -> tuple[TaskSummaryDto, ...]:
        """Every saved task, ordered by ID; empty when the store has none."""
        ...

    async def brief(self, task_id: str, step_id: str) -> BriefDto: ...

    async def decision_brief(self, task_id: str, node: str) -> DecisionBriefDto: ...

    async def events(self, task_id: str) -> tuple[EventDto, ...]:
        """The task's transition log, oldest first; raises UnknownTask."""
        ...
