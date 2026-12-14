from orca_planner.bounded_context.workflow.application.dtos.workflow_dto import IncompleteStepDto
from orca_planner.bounded_context.workflow.domain.entities.step import Step


def to_incomplete_step_dto(node: str, step: Step) -> IncompleteStepDto:
    return IncompleteStepDto(node=node, step=str(step.ref), missing=step.gaps())
