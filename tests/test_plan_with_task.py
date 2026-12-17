import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import pytest

from orca_planner.bounded_context.planning.application.dtos.step_dto import StepSpecDto
from orca_planner.bounded_context.planning.application.handlers.commands.create_plan_with_task_handler import (
    CreatePlanWithTask,
    CreatePlanWithTaskHandler,
)
from orca_planner.bounded_context.planning.application.ports.i_workflows import (
    CompiledWorkflowDto,
    GateSpecDto,
    RunDto,
)
from orca_planner.bounded_context.planning.domain.entities.event import TaskEvent
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.bounded_context.planning.domain.entities.task import Task
from orca_planner.bounded_context.planning.domain.repositories.i_planning_repository import (
    IPlanningRepository,
)
from orca_planner.exceptions.planning_errors import PlanExists, WorkflowGate


class MemoryStore:
    """In-memory planning repository and unit of work."""

    def __init__(self) -> None:
        self.tasks: dict[str, Task] = {}
        self.plans: dict[str, Plan] = {}
        self.events: list[TaskEvent] = []

    @asynccontextmanager
    async def write(self, *, create: bool = False) -> AsyncIterator[IPlanningRepository]:
        yield self  # type: ignore[misc]

    async def find_task(self, task_id: str) -> Task | None:
        return self.tasks.get(task_id)

    async def save_task(self, task: Task) -> None:
        self.tasks[task.id] = task

    async def log(self, task_id: str, events: list[TaskEvent]) -> None:
        self.events.extend(events)

    async def delete_task(self, task_id: str) -> None:
        self.tasks.pop(task_id, None)

    async def find_plan(self, plan_id: str) -> Plan | None:
        return self.plans.get(plan_id)

    async def save_plan(self, plan: Plan) -> None:
        self.plans[plan.id] = plan

    async def delete_plan(self, plan_id: str) -> None:
        self.plans.pop(plan_id, None)

    async def plan_of(self, task_id: str) -> str | None:
        return next((plan.id for plan in self.plans.values() if task_id in plan.tasks), None)


def step(key: str, *requires: str) -> StepSpecDto:
    return StepSpecDto(
        id=key,
        objective=f"Do {key}",
        instructions="Fixed prompt.",
        inputs=(),
        constraints=(),
        outputs=(f"{key}_out",),
        criteria=("done",),
        requires=requires,
        step_definition=f"{key}@1",
    )


class Catalog:
    def __init__(self, resolution: str | None) -> None:
        self.resolution = resolution
        self.pins: list[tuple[str, str]] = []

    def compile(self, ref: str, params: dict[str, str]) -> CompiledWorkflowDto:
        return CompiledWorkflowDto(
            ref="flow@1",
            params=params,
            steps=(step("a"), step("b", "pick"), step("c", "pick")),
            gates={
                "pick": GateSpecDto(
                    kind="decision",
                    requires=("a",),
                    branches={"left": ("b",), "right": ("c",)},
                    resolution=self.resolution,
                )
            },
        )

    def pin(self, ref: str, task_id: str) -> None:
        self.pins.append((ref, task_id))

    def record_run(self, ref: str, run: RunDto) -> None:
        raise AssertionError("task creation records no run")


def test_create_pins_the_workflow_and_retries_are_idempotent() -> None:
    store, catalog = MemoryStore(), Catalog("left")
    handler = CreatePlanWithTaskHandler(store, catalog)  # type: ignore[arg-type]
    command = CreatePlanWithTask(
        "csv", "Import CSV", hitl=False, workflow="flow", params={"x": "1"}
    )
    created = asyncio.run(handler.handle(command))
    task = created.tasks["csv"]
    assert (created.outcome, task.workflow) == ("saved", "flow@1")
    assert created.ready == ("csv:a",)
    assert catalog.pins == [("flow@1", "csv")]
    assert asyncio.run(handler.handle(command)).outcome == "unchanged"
    assert catalog.pins == [("flow@1", "csv")]
    other = CreatePlanWithTask("csv", "Import CSV", hitl=True, workflow="flow")
    with pytest.raises(PlanExists):
        asyncio.run(handler.handle(other))


def test_without_a_human_every_decision_is_settled_up_front() -> None:
    store, catalog = MemoryStore(), Catalog(None)
    handler = CreatePlanWithTaskHandler(store, catalog)  # type: ignore[arg-type]
    unattended = CreatePlanWithTask("csv", "Import CSV", hitl=False, workflow="flow")
    with pytest.raises(WorkflowGate) as error:
        asyncio.run(handler.handle(unattended))
    assert error.value.metadata == {"decisions": ["pick"]}
    assert store.plans == {} and store.tasks == {} and catalog.pins == []
    attended = CreatePlanWithTask("csv", "Import CSV", hitl=True, workflow="flow")
    created = asyncio.run(handler.handle(attended))
    assert store.tasks["csv"].gates["pick"].resolution is None
    assert created.open
