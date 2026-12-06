from typing import Literal

from orca_planner.utils import FrozenObject

StepKind = Literal["dispatch", "decide", "approve", "wait", "retry", "done"]


class StepDto(FrozenObject):
    kind: StepKind
    node: str | None
    title: str
    commands: tuple[str, ...]
    options: dict[str, tuple[str, ...]]
    blocked_by: tuple[str, ...]
    plan: str | None = None  # set only in program instructions


class BlockedDto(FrozenObject):
    node: str
    waiting_for: tuple[str, ...]
    plan: str | None = None


class InstructionsDto(FrozenObject):
    plan_id: str
    protocol: tuple[str, ...]
    steps: tuple[StepDto, ...]
    blocked: tuple[BlockedDto, ...]


class ProgramInstructionsDto(FrozenObject):
    program_id: str
    protocol: tuple[str, ...]
    steps: tuple[StepDto, ...]
    blocked: tuple[BlockedDto, ...]
