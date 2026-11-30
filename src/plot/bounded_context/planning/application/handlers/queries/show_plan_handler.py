from dataclasses import dataclass

from plot.bounded_context.planning.application.dtos.plan_dto import PlanDto
from plot.bounded_context.planning.application.ports.read_repositories import (
    IPlanReadRepository,
)


@dataclass(frozen=True)
class ShowPlan:
    id: str


@dataclass
class ShowPlanHandler:
    repository: IPlanReadRepository

    async def handle(self, query: ShowPlan) -> PlanDto:
        return await self.repository.show(query.id)
