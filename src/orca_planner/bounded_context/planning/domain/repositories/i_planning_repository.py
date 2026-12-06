from typing import Protocol

from orca_planner.bounded_context.planning.domain.repositories.i_plan_repository import (
    IPlanRepository,
)
from orca_planner.bounded_context.planning.domain.repositories.i_program_repository import (
    IProgramRepository,
)


class IPlanningRepository(IPlanRepository, IProgramRepository, Protocol): ...
