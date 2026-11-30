from dataclasses import dataclass
from typing import Literal, Self

from plot.bounded_context.planning.domain.entities.plan import Plan


@dataclass(frozen=True)
class CaseDto:
    request: str
    design: str | None


@dataclass(frozen=True)
class PlanDto:
    id: str
    request: str
    specification: str | None
    cases: tuple[CaseDto, ...]
    pending_cases: tuple[int, ...]
    next_step: str
    outcome: Literal["saved", "unchanged", "current"]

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
        )
