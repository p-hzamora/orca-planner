from typing import Literal

from orca_planner.interfaces.cli.responses import Response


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


class EvidenceResponse(Response):
    outputs: dict[str, str]
    criteria: dict[str, str]
    cases: dict[str, str]
    gui: dict[str, str]


class DispatchResponse(Response):
    marker: str
    run: str
    repo: str
    agent: str
    base: str | None
    remote_task: str | None
    dispatch_id: str | None
    workspace: str | None


class AttemptResponse(Response):
    assignment: str
    worker: str
    generation: int
    evidence: EvidenceResponse | None
    failure: str | None
    dispatch: DispatchResponse | None


class TaskResponse(Response):
    definition: DefinitionResponse
    blockers: tuple[str, ...]
    status: str
    attempts: tuple[AttemptResponse, ...]


class CaseResponse(Response):
    request: str
    design: str | None


class GateResponse(Response):
    kind: Literal["decision", "approval"]
    requires: tuple[str, ...]
    branches: dict[str, tuple[str, ...]]
    resolution: str | None
    skipped: bool
    label: str = ""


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
    gates: dict[str, GateResponse] = {}
