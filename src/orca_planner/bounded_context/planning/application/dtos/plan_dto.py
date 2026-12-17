from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any, Literal, Self

from orca_planner.bounded_context.planning.application.dtos.task_dto import TaskDto
from orca_planner.bounded_context.planning.domain.entities.link import Link, LinkMode
from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.bounded_context.planning.domain.entities.task import Task
from orca_planner.bounded_context.planning.domain.services.plan_readiness import (
    ImportedInput,
    cross_blockers,
    plan_ready,
)
from orca_planner.utils import FrozenObject


@dataclass(frozen=True)
class LinkDto:
    from_task: str
    to_task: str
    outputs: tuple[str, ...] = ()
    mode: str = "after-output"
    metadata: dict[str, Any] = field(default_factory=dict)
    line: int | None = None  # set by the parser only; None in stored views

    def to_link(self) -> Link:
        """The domain link; `line` is parse-time context and is dropped."""
        return Link(
            from_task=self.from_task,
            to_task=self.to_task,
            outputs=self.outputs,
            mode=LinkMode(self.mode),
            metadata=dict(self.metadata),
        )


def to_link_dto(link: Link) -> LinkDto:
    return LinkDto(
        from_task=link.from_task,
        to_task=link.to_task,
        outputs=link.outputs,
        mode=link.mode.value,
        metadata=dict(link.metadata),
    )


class TaskSpecDto(FrozenObject):
    id: str
    request: str  # the request text, already read from its file
    workflow: str  # NAME or NAME@VERSION
    params: dict[str, str] = {}
    line: int | None = None


class PlanSpecDto(FrozenObject):
    id: str
    hitl: bool
    tasks: tuple[TaskSpecDto, ...]  # file order
    links: tuple[LinkDto, ...]


class PlanDiagramDto(FrozenObject):
    """The generated link diagram of a plan; empty when the plan has no tasks."""

    mermaid: str


class ImportedInputsDto(FrozenObject):
    inputs: dict[str, str]  # input name -> archived output reference
    sources: dict[str, str]  # input name -> "TASK:STEP"

    @classmethod
    def of(cls, found: Mapping[str, ImportedInput]) -> Self:
        return cls(
            inputs={name: item.reference for name, item in found.items()},
            sources={name: str(item.source) for name, item in found.items()},
        )


class PlanSummaryDto(FrozenObject):
    """One line of the plan list."""

    plan_id: str
    open: bool
    hitl: bool
    task_count: int
    finished_count: int


class PlanListDto(FrozenObject):
    plans: tuple[PlanSummaryDto, ...]


@dataclass(frozen=True)
class PlanDto:
    id: str
    hitl: bool
    order: tuple[str, ...]  # plan order
    links: tuple[LinkDto, ...]
    # Keyed in plan order. Step blockers are qualified `TASK:NODE`, in-task ones first, and
    # `ready` of each task holds the plan-ready bare step IDs.
    tasks: dict[str, TaskDto]
    ready: tuple[str, ...]  # "TASK:STEP", plan order
    blocked: dict[str, tuple[str, ...]]  # "TASK:STEP" -> every blocker, qualified
    done: bool  # at least one task, and every task finished
    open: bool  # tasks may still be added (`plan create`); False for a compiled plan
    outcome: Literal["saved", "unchanged", "current"]
    mermaid: str = ""  # the generated link diagram; filled by `ShowPlanHandler`

    @classmethod
    def from_plan(
        cls,
        plan: Plan,
        tasks: Mapping[str, Task],
        outcome: Literal["saved", "unchanged", "current"],
    ) -> Self:
        across = cross_blockers(plan, tasks)
        ready = plan_ready(plan, tasks)
        ready_ids = set(ready)
        views: dict[str, TaskDto] = {}
        blocked: dict[str, tuple[str, ...]] = {}
        for task_id in plan.order():
            view = TaskDto.from_task(tasks[task_id], "current", plan_id=plan.id)
            steps = {}
            for key, step in view.steps.items():
                ref = f"{task_id}:{key}"
                # In-task blockers first, then the cross-task ones. `across` holds only
                # cross-task blockers and may map a step to an empty tuple (held by an
                # unsealed producer), so membership, not truthiness, says it is held.
                total = tuple(
                    dict.fromkeys(
                        (*(f"{task_id}:{b}" for b in step.blockers), *across.get(ref, ()))
                    )
                )
                steps[key] = step.model_copy(update={"blockers": total})
                if (total or ref in across) and step.status == "pending" and not step.children:
                    blocked[ref] = total
            views[task_id] = replace(
                view,
                steps=steps,
                ready=tuple(k for k in view.ready if f"{task_id}:{k}" in ready_ids),
            )
        return cls(
            id=plan.id,
            hitl=plan.hitl,
            order=plan.order(),
            links=tuple(to_link_dto(link) for link in plan.links),
            tasks=views,
            ready=ready,
            blocked=blocked,
            done=bool(plan.tasks) and all(tasks[t].finished for t in plan.tasks),
            open=plan.open,
            outcome=outcome,
        )
