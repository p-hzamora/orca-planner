from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.brief_dto import BriefDto
from orca_planner.bounded_context.planning.application.handlers.commands.keep_conclusion import (
    MemoryKeeper,
)
from orca_planner.bounded_context.planning.application.ports.i_workflows import IBriefRenderer
from orca_planner.bounded_context.planning.application.ports.read_repositories import (
    IPlanReadRepository,
    IProgramReadRepository,
)
from orca_planner.utils import FrozenObject


class TaskBrief(FrozenObject):
    plan_id: str
    task_id: str


@dataclass
class TaskBriefHandler:
    repository: IPlanReadRepository
    renderer: IBriefRenderer
    memory: MemoryKeeper | None = None
    programs: IProgramReadRepository | None = None

    async def handle(self, query: TaskBrief) -> BriefDto:
        brief = await self.repository.brief(query.plan_id, query.task_id)
        if self.programs is not None:
            imported = await self.programs.imports(query.plan_id, query.task_id)
            brief = brief.model_copy(
                update={
                    "inputs": {**brief.inputs, **imported.inputs},
                    "imports": imported.sources,
                }
            )
        if self.memory is not None and brief.task.step and brief.task.step.startswith("plan@"):
            notes, warnings = self.memory.recall(brief.request)
            brief = brief.model_copy(
                update={"prior_conclusions": tuple(notes), "warnings": tuple(warnings)}
            )
        return brief.model_copy(update={"content": self.renderer.render(brief)})
