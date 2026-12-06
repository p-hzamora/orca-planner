from typing import Protocol

from orca_planner.bounded_context.planning.domain.entities.program import Program


class IProgramRepository(Protocol):
    async def find_program(self, program_id: str) -> Program | None: ...

    async def save_program(self, program: Program) -> None: ...

    async def program_of(self, plan_id: str) -> Program | None:
        """The program the plan belongs to, if any."""
        ...
