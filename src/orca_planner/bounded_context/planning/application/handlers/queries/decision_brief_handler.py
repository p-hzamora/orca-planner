from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.brief_dto import DecisionBriefDto
from orca_planner.bounded_context.planning.application.ports.i_workflows import IBriefRenderer
from orca_planner.bounded_context.planning.application.ports.read_repositories import (
    IPlanReadRepository,
)


@dataclass(frozen=True)
class DecisionBrief:
    plan_id: str
    node: str


@dataclass
class DecisionBriefHandler:
    repository: IPlanReadRepository
    renderer: IBriefRenderer

    async def handle(self, query: DecisionBrief) -> DecisionBriefDto:
        brief = await self.repository.decision_brief(query.plan_id, query.node)
        return brief.model_copy(update={"content": self.renderer.render_decision(brief)})
