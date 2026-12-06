from contextlib import AbstractAsyncContextManager
from typing import Protocol

from orca_planner.bounded_context.planning.domain.repositories.i_planning_repository import (
    IPlanningRepository,
)


class IPlanningUnitOfWork(Protocol):
    def write(
        self, *, create: bool = False
    ) -> AbstractAsyncContextManager[IPlanningRepository]: ...
