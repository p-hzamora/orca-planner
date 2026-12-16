import dataclasses
from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.task_dto import TaskDto
from orca_planner.bounded_context.planning.application.ports.read_repositories import (
    ITaskReadRepository,
)
from orca_planner.bounded_context.planning.application.projections.task_drawing import draw_task
from orca_planner.shared.mermaid_draw import group_paths, normalize_expand, render


@dataclass(frozen=True)
class ShowTask:
    id: str
    expand: tuple[str, ...] = ()


@dataclass
class ShowTaskHandler:
    repository: ITaskReadRepository

    async def handle(self, query: ShowTask) -> TaskDto:
        dto = await self.repository.show(query.id)
        late_bound = any(step.spec.role for step in dto.steps.values())
        if not dto.instances and not late_bound:
            return dto
        drawing = draw_task(dto)
        return dataclasses.replace(
            dto,
            mermaid=render(drawing, normalize_expand(query.expand, drawing)),
            paths=group_paths(drawing),
        )
