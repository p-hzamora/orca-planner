from contextlib import AbstractAsyncContextManager
from typing import Protocol

from orca_planner.bounded_context.planning.domain.repositories.i_plan_repository import (
    IPlanRepository,
)


class IPlanningUnitOfWork(Protocol):
    def write(self, *, create: bool = False) -> AbstractAsyncContextManager[IPlanRepository]: ...
