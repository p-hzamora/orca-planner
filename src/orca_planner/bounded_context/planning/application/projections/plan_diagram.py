"""Generate the link diagram of a plan: one node per task, one edge per link.

A stateless projection over `PlanDto`, stored nowhere. Imports only application DTOs and the
shared drawing primitives.
"""

from orca_planner.bounded_context.planning.application.dtos.plan_dto import (
    LinkDto,
    PlanDiagramDto,
    PlanDto,
)
from orca_planner.shared.mermaid_draw import DrawEdge, Drawing, DrawNode, render

AFTER_TASK_LABEL = "after task"


def _label(link: LinkDto) -> str:
    outputs = ", ".join(link.outputs)
    if link.mode == "after-task":
        return f"{AFTER_TASK_LABEL}: {outputs}" if outputs else AFTER_TASK_LABEL
    return outputs


class PlanDiagramGenerator:
    """Draws the tasks of a plan in plan order and its links in link order."""

    def generate(self, plan: PlanDto) -> PlanDiagramDto:
        """The plan's diagram; `mermaid` is empty when the plan has no tasks."""
        if not plan.order:
            return PlanDiagramDto(mermaid="")
        drawing = Drawing(
            direction="TD",
            nodes=tuple(
                DrawNode(id=task_id, kind="task", text=(task_id,)) for task_id in plan.order
            ),
            groups=(),
            edges=tuple(
                DrawEdge(link.from_task, link.to_task, _label(link)) for link in plan.links
            ),
        )
        return PlanDiagramDto(mermaid=render(drawing, frozenset()))
