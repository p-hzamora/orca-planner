from typing import Literal

from plot.interfaces.cli.responses import Response


class DefinitionResponse(Response):
    id: str
    objective: str
    instructions: str
    inputs: tuple[str, ...]
    constraints: tuple[str, ...]
    outputs: tuple[str, ...]
    criteria: tuple[str, ...]
    requires: tuple[str, ...] = ()
    gui_checks: tuple[str, ...] = ()


class TaskResponse(Response):
    definition: DefinitionResponse
    blockers: tuple[str, ...]


class CaseResponse(Response):
    request: str
    design: str | None


class PlanResponse(Response):
    id: str
    request: str
    specification: str | None
    cases: tuple[CaseResponse, ...]
    pending_cases: tuple[int, ...]
    next_step: str
    outcome: Literal["saved", "unchanged", "current"]
    tasks: dict[str, TaskResponse]
    sealed: bool
    ready: tuple[str, ...]
