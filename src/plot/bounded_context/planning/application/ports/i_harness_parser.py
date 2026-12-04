from typing import Protocol

from plot.bounded_context.planning.application.dtos.harness_dto import HarnessDto


class IHarnessParser(Protocol):
    def parse(self, text: str) -> HarnessDto:
        """Raise InvalidDiagram listing every structural error."""
        ...
