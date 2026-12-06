from dataclasses import dataclass
from typing import Literal, Self

from orca_planner.bounded_context.planning.application.dtos.task_dto import (
    AttemptDto,
    DefinitionDto,
    TaskDto,
)
from orca_planner.bounded_context.planning.domain.entities.plan import Plan


@dataclass(frozen=True)
class CaseDto:
    request: str
    design: str | None


@dataclass(frozen=True)
class GateDto:
    kind: str
    requires: tuple[str, ...]
    branches: dict[str, tuple[str, ...]]
    resolution: str | None
    skipped: bool
    label: str = ""


@dataclass(frozen=True)
class PlanDto:
    id: str
    request: str
    specification: str | None
    cases: tuple[CaseDto, ...]
    pending_cases: tuple[int, ...]
    next_step: str
    outcome: Literal["saved", "unchanged", "current"]

    tasks: dict[str, TaskDto]
    sealed: bool
    ready: tuple[str, ...]
    gates: dict[str, GateDto]

    @classmethod
    def from_plan(cls, plan: Plan, outcome: Literal["saved", "unchanged", "current"]) -> Self:
        return cls(
            plan.id,
            plan.request,
            plan.specification,
            tuple(CaseDto(case.request, case.design) for case in plan.cases),
            tuple(plan.pending_cases),
            plan.next_step,
            outcome,
            {
                k: TaskDto(
                    definition=DefinitionDto.model_validate(t.definition),
                    blockers=plan.blockers(k),
                    status=plan.status(k),
                    attempts=tuple(AttemptDto.model_validate(a) for a in t.attempts),
                )
                for k, t in plan.tasks.items()
            },
            plan.sealed,
            plan.ready,
            {
                k: GateDto(g.kind, g.requires, g.branches, g.resolution, k in plan.skipped, g.label)
                for k, g in plan.gates.items()
            },
        )
