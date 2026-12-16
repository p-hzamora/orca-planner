from pathlib import Path
from typing import Protocol

from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanSpecDto


class IPlanParser(Protocol):
    def parse(self, text: str, base: Path) -> PlanSpecDto:
        """Raise InvalidPlanFile listing every problem. Reads each task's request file.

        `base` is the folder relative request paths resolve against.
        """
        ...
