from contextlib import AbstractAsyncContextManager
from typing import Protocol

from plot.bounded_context.planning.domain.repositories.i_plan_repository import IPlanRepository


class IPlanningUnitOfWork(Protocol):
    def write(self, *, create: bool = False) -> AbstractAsyncContextManager[IPlanRepository]: ...
