from typing import Protocol

from orca_planner.bounded_context.planning.domain.entities.plan import Plan


class IPlanRepository(Protocol):
    async def find_plan(self, plan_id: str) -> Plan | None: ...

    async def save_plan(self, plan: Plan) -> None: ...

    async def plan_of(self, task_id: str) -> str | None:
        """The ID of the plan the task belongs to, if any."""
        ...
