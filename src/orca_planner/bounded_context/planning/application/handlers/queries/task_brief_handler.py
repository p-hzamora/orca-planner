from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.brief_dto import BriefDto
from orca_planner.bounded_context.planning.application.ports.i_library import IBriefRenderer
from orca_planner.bounded_context.planning.application.ports.read_repositories import (
    IPlanReadRepository,
)
from orca_planner.utils import FrozenObject


class TaskBrief(FrozenObject):
    plan_id: str
    task_id: str


@dataclass
class TaskBriefHandler:
    repository: IPlanReadRepository
    renderer: IBriefRenderer

    async def handle(self, query: TaskBrief) -> BriefDto:
        brief = await self.repository.brief(query.plan_id, query.task_id)
        return brief.model_copy(update={"content": self.renderer.render(brief)})
