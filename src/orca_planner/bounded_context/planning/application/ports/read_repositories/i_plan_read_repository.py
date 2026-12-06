from typing import Protocol

from orca_planner.bounded_context.planning.application.dtos.brief_dto import BriefDto
from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto


class IPlanReadRepository(Protocol):
    async def show(self, plan_id: str) -> PlanDto: ...

    async def brief(self, plan_id: str, task_id: str) -> BriefDto: ...
