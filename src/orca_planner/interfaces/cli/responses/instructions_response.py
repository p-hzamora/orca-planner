from typing import Literal

from orca_planner.interfaces.cli.responses import Response
from orca_planner.interfaces.cli.responses.task_response import WorkerPreferenceResponse


class ActionResponse(Response):
    kind: Literal["dispatch", "decide", "approve", "wait", "retry", "done"]
    node: str | None
    title: str
    commands: tuple[str, ...]
    options: dict[str, tuple[str, ...]]
    blocked_by: tuple[str, ...]
    task: str | None = None
    worker: WorkerPreferenceResponse | None = None
    missing_skills: tuple[str, ...] = ()
    missing_agents: tuple[str, ...] = ()


class BlockedResponse(Response):
    node: str
    waiting_for: tuple[str, ...]
    task: str | None = None


class PlanInstructionsResponse(Response):
    plan_id: str
    protocol: tuple[str, ...]
    actions: tuple[ActionResponse, ...]
    blocked: tuple[BlockedResponse, ...]
