from typing import Protocol

from plot.bounded_context.planning.domain.entities.plan import Plan


class IPlanRepository(Protocol):
    async def find(self, plan_id: str) -> Plan | None: ...

    async def save(self, plan: Plan) -> None: ...
