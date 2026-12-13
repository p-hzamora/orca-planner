from typing import Literal

from orca_planner.interfaces.cli.responses import Response
from orca_planner.interfaces.cli.responses.plan_response import WorkerPreferenceResponse


class StepResponse(Response):
    kind: Literal["dispatch", "decide", "approve", "wait", "retry", "done"]
    node: str | None
    title: str
    commands: tuple[str, ...]
    options: dict[str, tuple[str, ...]]
    blocked_by: tuple[str, ...]
    plan: str | None = None
    worker: WorkerPreferenceResponse | None = None
    missing_skills: tuple[str, ...] = ()
    missing_agents: tuple[str, ...] = ()


class BlockedResponse(Response):
    node: str
    waiting_for: tuple[str, ...]
    plan: str | None = None


class InstructionsResponse(Response):
    plan_id: str
    protocol: tuple[str, ...]
    steps: tuple[StepResponse, ...]
    blocked: tuple[BlockedResponse, ...]


class ProgramInstructionsResponse(Response):
    program_id: str
    protocol: tuple[str, ...]
    steps: tuple[StepResponse, ...]
    blocked: tuple[BlockedResponse, ...]
