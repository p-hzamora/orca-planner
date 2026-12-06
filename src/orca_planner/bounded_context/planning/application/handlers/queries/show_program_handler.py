from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.program_dto import ProgramDto
from orca_planner.bounded_context.planning.application.ports.read_repositories import (
    IProgramReadRepository,
)
from orca_planner.utils import FrozenObject


class ShowProgram(FrozenObject):
    program_id: str


@dataclass
class ShowProgramHandler:
    repository: IProgramReadRepository

    async def handle(self, query: ShowProgram) -> ProgramDto:
        return await self.repository.program(query.program_id)
