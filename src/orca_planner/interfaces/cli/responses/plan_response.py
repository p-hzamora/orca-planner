from typing import Any, Literal

from orca_planner.bounded_context.planning.application.dtos.plan_dto import LinkDto, PlanDto
from orca_planner.interfaces.cli.responses import Response


class LinkResponse(Response):
    from_task: str
    to_task: str
    outputs: tuple[str, ...]
    mode: str
    metadata: dict[str, Any]


def to_link_response(dto: LinkDto) -> LinkResponse:
    return LinkResponse(
        from_task=dto.from_task,
        to_task=dto.to_task,
        outputs=dto.outputs,
        mode=dto.mode,
        metadata=dict(dto.metadata),
    )


class PlanStepResponse(Response):
    status: str
    blockers: tuple[str, ...]


class PlanTaskResponse(Response):
    next_step: str
    workflow: str | None
    finished: bool
    ready: tuple[str, ...]
    steps: dict[str, PlanStepResponse]


class PlanResponse(Response):
    """Key order is the JSON key order of `plan show`."""

    id: str
    outcome: Literal["saved", "unchanged", "current"]
    hitl: bool
    open: bool
    order: tuple[str, ...]
    links: tuple[LinkResponse, ...]
    done: bool
    ready: tuple[str, ...]
    blocked: dict[str, tuple[str, ...]]
    tasks: dict[str, PlanTaskResponse]
    mermaid: str

    @classmethod
    def from_dto(cls, dto: PlanDto) -> "PlanResponse":
        return cls(
            id=dto.id,
            outcome=dto.outcome,
            hitl=dto.hitl,
            open=dto.open,
            order=dto.order,
            links=tuple(to_link_response(link) for link in dto.links),
            done=dto.done,
            ready=dto.ready,
            blocked=dto.blocked,
            tasks={
                task_id: PlanTaskResponse(
                    next_step=task.next_step,
                    workflow=task.workflow,
                    finished=task.finished,
                    ready=task.ready,
                    steps={
                        key: PlanStepResponse(status=step.status, blockers=step.blockers)
                        for key, step in task.steps.items()
                    },
                )
                for task_id, task in dto.tasks.items()
            },
            mermaid=dto.mermaid,
        )


class PlanSummaryResponse(Response):
    plan_id: str
    open: bool
    hitl: bool
    task_count: int
    finished_count: int


class PlanListResponse(Response):
    plans: tuple[PlanSummaryResponse, ...]
