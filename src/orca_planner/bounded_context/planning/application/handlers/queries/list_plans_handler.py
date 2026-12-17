from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanListDto
from orca_planner.bounded_context.planning.application.ports.read_repositories import (
    IPlanReadRepository,
)


@dataclass(frozen=True)
class ListPlans:
    pass


@dataclass
class ListPlansHandler:
    repository: IPlanReadRepository

    async def handle(self, query: ListPlans) -> PlanListDto:
        return PlanListDto(plans=await self.repository.plan_summaries())
