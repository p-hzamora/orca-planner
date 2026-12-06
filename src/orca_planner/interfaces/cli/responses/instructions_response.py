from typing import Literal

from orca_planner.interfaces.cli.responses import Response


class StepResponse(Response):
    kind: Literal["dispatch", "decide", "approve", "wait", "retry", "done"]
    node: str | None
    title: str
    commands: tuple[str, ...]
    options: dict[str, tuple[str, ...]]
    blocked_by: tuple[str, ...]


class BlockedResponse(Response):
    node: str
    waiting_for: tuple[str, ...]


class InstructionsResponse(Response):
    plan_id: str
    protocol: tuple[str, ...]
    steps: tuple[StepResponse, ...]
    blocked: tuple[BlockedResponse, ...]
