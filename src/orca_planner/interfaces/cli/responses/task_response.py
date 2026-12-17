from typing import Literal

from pydantic import Field

from orca_planner.interfaces.cli.responses import Response


class OptionalToolResponse(Response):
    kind: Literal["skill", "agent", "tool"]
    name: str
    use: str
    otherwise: str = ""


class BindingResponse(Response):
    step: str
    output: str


class WorkerPreferenceResponse(Response):
    model: str | None = None
    effort: str | None = None
    # Legacy; shown only when a stored worker still carries it.
    agent: str | None = Field(default=None, exclude_if=lambda value: value is None)


class StepSpecResponse(Response):
    id: str
    objective: str
    instructions: str
    inputs: tuple[str, ...]
    constraints: tuple[str, ...]
    outputs: tuple[str, ...]
    criteria: tuple[str, ...]
    requires: tuple[str, ...] = ()
    gui_checks: tuple[str, ...] = ()
    step_definition: str | None = None
    params: dict[str, str] = {}
    writes: tuple[str, ...] = ()
    reads_forbidden: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()
    agents: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    optional: tuple[OptionalToolResponse, ...] = ()
    split_from: str | None = None
    profile: str | None = None
    bindings: dict[str, BindingResponse] | None = None
    worker: WorkerPreferenceResponse | None = None
    role: str | None = None
    variant: str | None = None


class EvidenceResponse(Response):
    outputs: dict[str, str]
    criteria: dict[str, str]
    gui: dict[str, str]


class DispatchResponse(Response):
    marker: str
    name: str
    run: str
    repo: str | None = None
    agent: str
    model: str | None = None
    base: str | None
    effort: str | None = None
    placement: str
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


class StepResponse(Response):
    spec: StepSpecResponse
    blockers: tuple[str, ...]
    status: str
    attempts: tuple[AttemptResponse, ...]
    children: tuple[str, ...]
    split_reason: str | None


class GateResponse(Response):
    kind: Literal["decision", "approval"]
    requires: tuple[str, ...]
    branches: dict[str, tuple[str, ...]]
    resolution: str | None
    skipped: bool
    label: str = ""
    decider: Literal["rule", "person", "agent"] = "person"
    step_definition: str | None = None
    reason: str | None = None
    loops: dict[str, tuple[str, ...]] = {}
    when: dict[str, str] = {}
    max_loops: int = 3
    rounds: int = 0
    worker: WorkerPreferenceResponse | None = None


class TaskResponse(Response):
    id: str
    plan_id: str | None
    request: str
    hitl: bool
    workflow: str | None
    params: dict[str, str]
    next_step: str
    outcome: Literal["saved", "unchanged", "current"]
    steps: dict[str, StepResponse]
    sealed: bool
    ready: tuple[str, ...]
    gates: dict[str, GateResponse] = {}
    warnings: tuple[str, ...] = ()
    pins: tuple[str, ...] = ()
    instances: dict[str, str] = {}
    mermaid: str = ""
    paths: tuple[str, ...] = ()


class TaskSummaryResponse(Response):
    id: str
    plan_id: str | None
    request: str
    hitl: bool
    workflow: str | None
    next_step: str
    sealed: bool
    statuses: dict[str, int]
    ready: tuple[str, ...]
    waiting: tuple[str, ...]


class TaskListResponse(Response):
    tasks: tuple[TaskSummaryResponse, ...]
