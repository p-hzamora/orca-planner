from typing import Protocol

from orca_planner.bounded_context.planning.application.dtos.plan_dto import (
    ImportedInputsDto,
    PlanDto,
    PlanSummaryDto,
)


class IPlanReadRepository(Protocol):
    async def plan(self, plan_id: str) -> PlanDto:
        """The plan, its tasks as read, and cross-task readiness. Raises UnknownPlan."""
        ...

    async def imports(self, task_id: str, step_id: str) -> ImportedInputsDto:
        """Imported inputs of a step. Empty when the task is outside a plan or the step
        imports nothing. Raises UnknownTask for an unknown task and WorkflowGate when a
        producer has not completed."""
        ...

    async def plan_summaries(self) -> tuple[PlanSummaryDto, ...]:
        """Every saved plan, ordered by plan ID; empty when the store has none.

        A member task that is gone (an interrupted plan delete) is left out of the counts.
        """
        ...
