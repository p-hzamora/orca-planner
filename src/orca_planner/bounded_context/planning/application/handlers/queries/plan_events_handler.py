from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.event_dto import EventLogDto
from orca_planner.bounded_context.planning.application.ports.read_repositories.i_plan_read_repository import (
    IPlanReadRepository,
)


@dataclass(frozen=True)
class PlanEvents:
    id: str


@dataclass
class PlanEventsHandler:
    repository: IPlanReadRepository

    async def handle(self, query: PlanEvents) -> EventLogDto:
        return EventLogDto(plan_id=query.id, events=await self.repository.events(query.id))
