from collections import Counter
from dataclasses import dataclass, field
from typing import Literal, Self

from orca_planner.bounded_context.planning.application.dtos.task_dto import (
    AttemptDto,
    DefinitionDto,
    TaskDto,
    WorkerPreferenceDto,
)
from orca_planner.bounded_context.planning.domain.entities.plan import Plan


@dataclass(frozen=True)
class GateDto:
    kind: str
    requires: tuple[str, ...]
    branches: dict[str, tuple[str, ...]]
    resolution: str | None
    skipped: bool
    label: str = ""
    decider: str = "person"
    step: str | None = None
    reason: str | None = None
    loops: dict[str, tuple[str, ...]] = field(default_factory=dict)
    when: dict[str, str] = field(default_factory=dict)
    max_loops: int = 3
    rounds: int = 0
    worker: WorkerPreferenceDto | None = None

    @property
    def options(self) -> tuple[str, ...]:
        if self.kind == "approval":
            return ("approved", "rejected") if "rejected" in self.branches else ("approved",)
        return tuple(self.branches)


@dataclass(frozen=True)
class PlanDto:
    id: str
    request: str
    hitl: bool
    workflow: str | None
    params: dict[str, str]
    next_step: str
    outcome: Literal["saved", "unchanged", "current"]

    tasks: dict[str, TaskDto]
    sealed: bool
    ready: tuple[str, ...]
    gates: dict[str, GateDto]
    # Problems that did not stop the command, such as an unreachable memory store.
    warnings: tuple[str, ...] = ()
    # Composed plans only: every workflow version, the instance paths and their drawing.
    pins: tuple[str, ...] = ()
    instances: dict[str, str] = field(default_factory=dict)
    mermaid: str = ""
    paths: tuple[str, ...] = ()

    @classmethod
    def from_plan(
        cls,
        plan: Plan,
        outcome: Literal["saved", "unchanged", "current"],
        warnings: tuple[str, ...] = (),
    ) -> Self:
        instances = dict(plan.workflow.instances) if plan.workflow else {}
        return cls(
            plan.id,
            plan.request,
            plan.hitl,
            plan.workflow.ref if plan.workflow else None,
            dict(plan.workflow.params) if plan.workflow else {},
            plan.next_step,
            outcome,
            {
                k: TaskDto(
                    definition=DefinitionDto.model_validate(t.definition),
                    blockers=plan.blockers(k),
                    status=plan.status(k),
                    attempts=tuple(AttemptDto.model_validate(a) for a in t.attempts),
                    children=t.children,
                    split_reason=t.split_reason,
                )
                for k, t in plan.tasks.items()
            },
            plan.sealed,
            plan.ready,
            {
                k: GateDto(
                    g.kind,
                    g.requires,
                    g.branches,
                    g.resolution,
                    k in plan.skipped,
                    g.label,
                    g.decider,
                    g.step,
                    g.reason,
                    dict(g.loops),
                    dict(g.when),
                    g.max_loops,
                    g.rounds,
                    None if g.worker is None else WorkerPreferenceDto.model_validate(g.worker),
                )
                for k, g in plan.gates.items()
            },
            warnings,
            plan.workflow.refs() if plan.workflow and instances else (),
            instances,
        )


@dataclass(frozen=True)
class PlanSummaryDto:
    """One line of the plan list: enough to pick a plan and see what it waits for."""

    id: str
    request: str
    hitl: bool
    workflow: str | None
    next_step: str
    sealed: bool
    statuses: dict[str, int]
    ready: tuple[str, ...]
    waiting: tuple[str, ...]

    @classmethod
    def from_plan(cls, plan: Plan) -> Self:
        return cls(
            plan.id,
            plan.request,
            plan.hitl,
            plan.workflow.ref if plan.workflow else None,
            plan.next_step,
            plan.sealed,
            dict(sorted(Counter(plan.status(k) for k in plan.tasks).items())),
            plan.ready,
            plan.waiting,
        )


@dataclass(frozen=True)
class PlanListDto:
    plans: tuple[PlanSummaryDto, ...]
