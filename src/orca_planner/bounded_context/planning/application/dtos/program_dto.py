from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Literal, Self

from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.bounded_context.planning.domain.entities.program import Program
from orca_planner.bounded_context.planning.domain.services.program_readiness import (
    ImportedInput,
    cross_blockers,
    program_ready,
)
from orca_planner.utils import FrozenObject


@dataclass(frozen=True)
class LinkDto:
    producer: str
    consumer: str
    output: str
    line: int | None = None  # set by the parser only; None in stored views


class PlanSpecDto(FrozenObject):
    id: str
    request: str  # the request text, already read from its file
    workflow: str  # NAME or NAME@VERSION
    params: dict[str, str] = {}
    line: int | None = None


class ProgramSpecDto(FrozenObject):
    id: str
    hitl: bool
    plans: tuple[PlanSpecDto, ...]  # diagram order
    links: tuple[LinkDto, ...]  # one per output


class ImportedInputsDto(FrozenObject):
    inputs: dict[str, str]  # input name -> archived output reference
    sources: dict[str, str]  # input name -> "plan:task"

    @classmethod
    def of(cls, found: Mapping[str, ImportedInput]) -> Self:
        return cls(
            inputs={name: item.reference for name, item in found.items()},
            sources={name: str(item.source) for name, item in found.items()},
        )


@dataclass(frozen=True)
class ProgramDto:
    id: str
    hitl: bool
    order: tuple[str, ...]  # program order
    links: tuple[LinkDto, ...]
    # Keyed in program order. Task blockers are qualified `plan:node`, in-plan ones first,
    # and `ready` holds the program-ready bare task IDs.
    plans: dict[str, PlanDto]
    ready: tuple[str, ...]  # "plan:task", program order
    blocked: dict[str, tuple[str, ...]]  # "plan:task" -> every blocker, qualified
    done: bool  # at least one plan, and every plan finished
    open: bool  # plans may still be added (`program create`); False for a compiled program
    outcome: Literal["saved", "unchanged", "current"]

    @classmethod
    def from_program(
        cls,
        program: Program,
        plans: Mapping[str, Plan],
        outcome: Literal["saved", "unchanged", "current"],
    ) -> Self:
        across = cross_blockers(program, plans)
        ready = program_ready(program, plans)
        ready_ids = set(ready)
        views: dict[str, PlanDto] = {}
        blocked: dict[str, tuple[str, ...]] = {}
        for plan_id in program.order():
            plan = plans[plan_id]
            view = PlanDto.from_plan(plan, "current")
            tasks = {}
            for key, task in view.tasks.items():
                total = tuple(
                    dict.fromkeys(
                        (
                            *(f"{plan_id}:{b}" for b in task.blockers),
                            *across.get(f"{plan_id}:{key}", ()),
                        )
                    )
                )
                tasks[key] = task.model_copy(update={"blockers": total})
                if total and task.status == "pending" and not task.children:
                    blocked[f"{plan_id}:{key}"] = total
            views[plan_id] = replace(
                view,
                tasks=tasks,
                ready=tuple(k for k in view.ready if f"{plan_id}:{k}" in ready_ids),
            )
        return cls(
            id=program.id,
            hitl=program.hitl,
            order=program.order(),
            links=tuple(LinkDto(k.producer, k.consumer, k.output) for k in program.links),
            plans=views,
            ready=ready,
            blocked=blocked,
            done=bool(program.plans) and all(plans[p].finished for p in program.plans),
            open=program.open,
            outcome=outcome,
        )
