import dataclasses
from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto
from orca_planner.bounded_context.planning.application.ports.read_repositories import (
    IPlanReadRepository,
)
from orca_planner.bounded_context.planning.application.projections.plan_diagram import (
    PlanDiagramGenerator,
)
from orca_planner.utils import FrozenObject


class ShowPlan(FrozenObject):
    plan_id: str


@dataclass
class ShowPlanHandler:
    repository: IPlanReadRepository
    diagram: PlanDiagramGenerator

    async def handle(self, query: ShowPlan) -> PlanDto:
        dto = await self.repository.plan(query.plan_id)
        return dataclasses.replace(dto, mermaid=self.diagram.generate(dto).mermaid)
