from typing import Protocol

from orca_planner.bounded_context.planning.application.dtos.harness_dto import HarnessDto


class IHarnessParser(Protocol):
    def parse(self, text: str) -> HarnessDto:
        """Raise InvalidDiagram listing every structural error."""
        ...
