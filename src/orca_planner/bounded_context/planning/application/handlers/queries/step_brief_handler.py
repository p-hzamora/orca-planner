from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.brief_dto import BriefDto
from orca_planner.bounded_context.planning.application.handlers.commands.keep_conclusion import (
    MemoryKeeper,
)
from orca_planner.bounded_context.planning.application.ports.i_workflows import IBriefRenderer
from orca_planner.bounded_context.planning.application.ports.read_repositories import (
    IPlanReadRepository,
    ITaskReadRepository,
)
from orca_planner.utils import FrozenObject


class StepBrief(FrozenObject):
    task_id: str
    step_id: str


@dataclass
class StepBriefHandler:
    repository: ITaskReadRepository
    renderer: IBriefRenderer
    memory: MemoryKeeper | None = None
    plans: IPlanReadRepository | None = None

    async def handle(self, query: StepBrief) -> BriefDto:
        brief = await self.repository.brief(query.task_id, query.step_id)
        if self.plans is not None:
            imported = await self.plans.imports(query.task_id, query.step_id)
            brief = brief.model_copy(
                update={
                    "inputs": {**brief.inputs, **imported.inputs},
                    "imports": imported.sources,
                }
            )
        step_definition = brief.step.step_definition
        if self.memory is not None and step_definition and step_definition.startswith("plan@"):
            notes, warnings = self.memory.recall(brief.request)
            brief = brief.model_copy(
                update={"prior_conclusions": tuple(notes), "warnings": tuple(warnings)}
            )
        return brief.model_copy(update={"content": self.renderer.render(brief)})
