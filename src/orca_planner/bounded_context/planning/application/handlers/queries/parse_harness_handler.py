from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.harness_dto import HarnessDto
from orca_planner.bounded_context.planning.application.ports.i_harness_parser import IHarnessParser


@dataclass(frozen=True)
class ParseHarness:
    text: str


@dataclass
class ParseHarnessHandler:
    """Checks a harness without touching the store."""

    parser: IHarnessParser

    def handle(self, query: ParseHarness) -> HarnessDto:
        return self.parser.parse(query.text)
