from pathlib import Path
from typing import Protocol

from orca_planner.bounded_context.planning.application.dtos.program_dto import ProgramSpecDto


class IProgramParser(Protocol):
    def parse(self, text: str, base: Path) -> ProgramSpecDto:
        """Raise InvalidProgram listing every syntax error. Reads each plan's request file."""
        ...
