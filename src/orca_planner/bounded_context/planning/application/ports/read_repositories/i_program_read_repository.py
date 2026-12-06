from typing import Protocol

from orca_planner.bounded_context.planning.application.dtos.program_dto import (
    ImportedInputsDto,
    ProgramDto,
)


class IProgramReadRepository(Protocol):
    async def program(self, program_id: str) -> ProgramDto:
        """The program, its plans as read, and cross-plan readiness. Raises UnknownProgram."""
        ...

    async def imports(self, plan_id: str, task_id: str) -> ImportedInputsDto:
        """Imported inputs of a task. Empty when the plan is outside a program or the task
        imports nothing. Raises UnknownPlan for an unknown plan and WorkflowGate when a
        producer has not completed."""
        ...
