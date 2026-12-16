from typing import Literal

from orca_planner.bounded_context.planning.application.dtos.step_dto import (
    WorkerPreferenceDto,
)
from orca_planner.utils import FrozenObject

ActionKind = Literal["dispatch", "decide", "approve", "wait", "retry", "done"]


class ActionDto(FrozenObject):
    kind: ActionKind
    node: str | None
    title: str
    commands: tuple[str, ...]
    options: dict[str, tuple[str, ...]]
    blocked_by: tuple[str, ...]
    task: str | None = None  # the task the action belongs to
    worker: WorkerPreferenceDto | None = None
    # Required by a dispatch action's step and not installed on this machine.
    missing_skills: tuple[str, ...] = ()
    missing_agents: tuple[str, ...] = ()


class BlockedDto(FrozenObject):
    node: str
    waiting_for: tuple[str, ...]
    task: str | None = None


class PlanInstructionsDto(FrozenObject):
    plan_id: str
    protocol: tuple[str, ...]
    actions: tuple[ActionDto, ...]
    blocked: tuple[BlockedDto, ...]
