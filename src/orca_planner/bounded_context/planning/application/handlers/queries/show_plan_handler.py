import dataclasses
from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto
from orca_planner.bounded_context.planning.application.ports.read_repositories import (
    IPlanReadRepository,
)
from orca_planner.bounded_context.planning.application.projections.plan_drawing import draw_plan
from orca_planner.shared.mermaid_draw import group_paths, normalize_expand, render


@dataclass(frozen=True)
class ShowPlan:
    id: str
    expand: tuple[str, ...] = ()


@dataclass
class ShowPlanHandler:
    repository: IPlanReadRepository

    async def handle(self, query: ShowPlan) -> PlanDto:
        dto = await self.repository.show(query.id)
        late_bound = any(task.definition.role for task in dto.tasks.values())
        if not dto.instances and not late_bound:
            return dto
        drawing = draw_plan(dto)
        return dataclasses.replace(
            dto,
            mermaid=render(drawing, normalize_expand(query.expand, drawing)),
            paths=group_paths(drawing),
        )
