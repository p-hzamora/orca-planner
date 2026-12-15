"""Which worker a node asks for: the node's own declaration, else its step's."""

from orca_planner.bounded_context.workflow.domain.entities.step import Step, Worker
from orca_planner.bounded_context.workflow.domain.entities.workflow import WorkflowNode


def effective_worker(node: WorkflowNode, step: Step | None) -> Worker | None:
    """The node's worker replaces the step's wholesale; nothing declared, or an empty
    Worker (model and effort both None), gives None."""
    chosen = node.worker if node.worker is not None else (step.worker if step else None)
    if chosen is None or (chosen.model is None and chosen.effort is None):
        return None
    return chosen
