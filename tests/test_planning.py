import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest

from orca_planner.bounded_context.planning.application.dtos.task_dto import DefinitionDto
from orca_planner.bounded_context.planning.application.handlers.commands.create_plan_handler import (
    CreatePlan,
    CreatePlanHandler,
)
from orca_planner.bounded_context.planning.application.ports.i_workflows import (
    CompiledWorkflowDto,
    GateSpecDto,
    RunDto,
)
from orca_planner.bounded_context.planning.domain.entities.event import PlanEvent
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.bounded_context.planning.domain.repositories.i_plan_repository import (
    IPlanRepository,
)
from orca_planner.exceptions.planning_errors import PlanExists, WorkflowGate


class MemoryPlans:
    def __init__(self) -> None:
        self.plans: dict[str, Plan] = {}
        self.events: list[PlanEvent] = []

    @asynccontextmanager
    async def write(self, *, create: bool = False) -> AsyncIterator[IPlanRepository]:
        yield self

    async def find(self, plan_id: str) -> Plan | None:
        return self.plans.get(plan_id)

    async def save(self, plan: Plan) -> None:
        self.plans[plan.id] = plan

    async def log(self, plan_id: str, events: list[PlanEvent]) -> None:
        self.events.extend(events)


def task(key: str, *requires: str) -> DefinitionDto:
    return DefinitionDto(
        id=key,
        objective=f"Do {key}",
        instructions="Fixed prompt.",
        inputs=(),
        constraints=(),
        outputs=(f"{key}_out",),
        criteria=("done",),
        requires=requires,
        step=f"{key}@1",
    )


class Catalog:
    def __init__(self, resolution: str | None) -> None:
        self.resolution = resolution
        self.pins: list[tuple[str, str]] = []

    def compile(self, ref: str, params: dict[str, str]) -> CompiledWorkflowDto:
        return CompiledWorkflowDto(
            ref="flow@1",
            params=params,
            tasks=(task("a"), task("b", "pick"), task("c", "pick")),
            gates={
                "pick": GateSpecDto(
                    kind="decision",
                    requires=("a",),
                    branches={"left": ("b",), "right": ("c",)},
                    resolution=self.resolution,
                )
            },
        )

    def pin(self, ref: str, plan_id: str) -> None:
        self.pins.append((ref, plan_id))

    def record_run(self, ref: str, run: RunDto) -> None:
        raise AssertionError("plan creation records no run")


def test_create_pins_the_workflow_and_retries_are_idempotent() -> None:
    store, catalog = MemoryPlans(), Catalog("left")
    handler = CreatePlanHandler(store, catalog)
    command = CreatePlan("csv", "Import CSV", hitl=False, workflow="flow", params={"x": "1"})
    created = asyncio.run(handler.handle(command))
    assert (created.outcome, created.workflow, created.sealed) == ("saved", "flow@1", True)
    assert created.ready == ("a",)
    assert catalog.pins == [("flow@1", "csv")]
    assert asyncio.run(handler.handle(command)).outcome == "unchanged"
    assert catalog.pins == [("flow@1", "csv")]
    with pytest.raises(PlanExists):
        asyncio.run(handler.handle(CreatePlan("csv", "Import CSV", hitl=True, workflow="flow")))


def test_without_a_human_every_decision_is_settled_up_front() -> None:
    store, catalog = MemoryPlans(), Catalog(None)
    handler = CreatePlanHandler(store, catalog)
    with pytest.raises(WorkflowGate) as error:
        asyncio.run(handler.handle(CreatePlan("csv", "Import CSV", hitl=False, workflow="flow")))
    assert error.value.metadata == {"decisions": ["pick"]}
    assert store.plans == {} and catalog.pins == []
    plan = asyncio.run(handler.handle(CreatePlan("csv", "Import CSV", hitl=True, workflow="flow")))
    assert plan.sealed and plan.gates["pick"].resolution is None
