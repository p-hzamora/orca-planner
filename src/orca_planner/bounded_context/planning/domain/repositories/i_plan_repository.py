from typing import Protocol

from orca_planner.bounded_context.planning.domain.entities.event import PlanEvent
from orca_planner.bounded_context.planning.domain.entities.plan import Plan


class IPlanRepository(Protocol):
    async def find(self, plan_id: str) -> Plan | None: ...

    async def save(self, plan: Plan) -> None: ...

    async def log(self, plan_id: str, events: list[PlanEvent]) -> None:
        """Append to the plan's transition log in the same transaction as its saves."""
        ...

    async def delete(self, plan_id: str) -> None:
        """Remove the plan record and its event log. An unknown ID is a no-op.

        Takes effect when the unit of work commits.
        """
        ...
