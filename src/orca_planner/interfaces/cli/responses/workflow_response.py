from typing import Literal

from orca_planner.interfaces.cli.responses import Response
from orca_planner.interfaces.cli.responses.step_definition_response import WorkerResponse


class WorkflowParamResponse(Response):
    type: Literal["bool", "str"]
    default: str | None
    description: str
    values: tuple[str, ...] = ()


class WorkflowNodeResponse(Response):
    kind: Literal["task", "decision", "approval", "workflow"]
    label: str
    uses: str
    with_params: dict[str, str]
    resolve: str | None
    by: str | None = None
    when: dict[str, str] = {}
    max_loops: int | None = None
    outputs: dict[str, str] = {}
    worker: WorkerResponse | None = None
    variant: str | None = None


class EdgeResponse(Response):
    source: str
    target: str
    label: str | None


class WorkflowResponse(Response):
    id: str
    version: int
    status: Literal["draft", "tested", "deprecated"]
    description: str
    params: dict[str, WorkflowParamResponse]
    diagram: str
    nodes: dict[str, WorkflowNodeResponse]
    edges: tuple[EdgeResponse, ...]
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()


class RunStatsResponse(Response):
    started: int
    finished: int
    passed: int
    failed_attempts: int


class BundleResponse(Response):
    steps: tuple[str, ...]
    workflows: tuple[str, ...]
    outcome: Literal["exported", "imported", "unchanged"]
    added: tuple[str, ...]


class IncompleteStepResponse(Response):
    node: str
    step: str
    missing: tuple[str, ...]


class WorkflowEntryResponse(Response):
    workflow: WorkflowResponse
    layer: str
    versions: tuple[int, ...]
    pinned_by: tuple[str, ...]
    needs_human: tuple[str, ...]
    missing_skills: tuple[str, ...]
    missing_agents: tuple[str, ...]
    warnings: tuple[str, ...]
    stats: RunStatsResponse
    mermaid: str
    outcome: Literal["created", "saved", "versioned", "unchanged", "current", "valid", "promoted"]
    paths: tuple[str, ...] = ()
    incomplete_steps: tuple[IncompleteStepResponse, ...] = ()


class WorkflowListResponse(Response):
    workflows: tuple[WorkflowEntryResponse, ...]
