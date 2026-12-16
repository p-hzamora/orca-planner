from typing import Literal

from orca_planner.bounded_context.planning.application.dtos.program_dto import ProgramDto
from orca_planner.interfaces.cli.responses import Response


class LinkResponse(Response):
    producer: str
    consumer: str
    output: str


class ProgramTaskResponse(Response):
    status: str
    blockers: tuple[str, ...]


class ProgramPlanResponse(Response):
    next_step: str
    workflow: str | None
    finished: bool
    ready: tuple[str, ...]
    tasks: dict[str, ProgramTaskResponse]


class ProgramResponse(Response):
    id: str
    outcome: Literal["saved", "unchanged", "current"]
    hitl: bool
    open: bool
    order: tuple[str, ...]
    links: tuple[LinkResponse, ...]
    done: bool
    ready: tuple[str, ...]
    blocked: dict[str, tuple[str, ...]]
    plans: dict[str, ProgramPlanResponse]

    @classmethod
    def from_dto(cls, dto: ProgramDto) -> "ProgramResponse":
        return cls(
            id=dto.id,
            outcome=dto.outcome,
            hitl=dto.hitl,
            open=dto.open,
            order=dto.order,
            links=tuple(
                LinkResponse(producer=k.producer, consumer=k.consumer, output=k.output)
                for k in dto.links
            ),
            done=dto.done,
            ready=dto.ready,
            blocked=dto.blocked,
            plans={
                plan_id: ProgramPlanResponse(
                    next_step=plan.next_step,
                    workflow=plan.workflow,
                    finished=plan.next_step == "review",
                    ready=plan.ready,
                    tasks={
                        key: ProgramTaskResponse(status=task.status, blockers=task.blockers)
                        for key, task in plan.tasks.items()
                    },
                )
                for plan_id, plan in dto.plans.items()
            },
        )
