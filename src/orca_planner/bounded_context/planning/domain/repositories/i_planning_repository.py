from typing import Protocol

from orca_planner.bounded_context.planning.domain.repositories.i_plan_repository import (
    IPlanRepository,
)
from orca_planner.bounded_context.planning.domain.repositories.i_task_repository import (
    ITaskRepository,
)


class IPlanningRepository(ITaskRepository, IPlanRepository, Protocol): ...
