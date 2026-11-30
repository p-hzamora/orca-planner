from typing import Protocol

from plot.bounded_context.planning.application.dtos.plan_dto import PlanDto


class IPlanReadRepository(Protocol):
    async def show(self, plan_id: str) -> PlanDto: ...
