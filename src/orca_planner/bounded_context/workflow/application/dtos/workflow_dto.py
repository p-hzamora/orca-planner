from typing import Literal

from orca_planner.bounded_context.workflow.application.dtos.step_dto import WorkerDto
from orca_planner.utils import FrozenObject


class WorkflowParamDto(FrozenObject):
    type: Literal["bool", "str"]
    default: str | None
    description: str
    values: tuple[str, ...] = ()


class WorkflowNodeDto(FrozenObject):
    kind: Literal["task", "decision", "approval", "workflow"]
    label: str
    uses: str
    with_params: dict[str, str]
    resolve: str | None
    by: str | None = None
    when: dict[str, str] = {}
    max_loops: int | None = None
    outputs: dict[str, str] = {}
    worker: WorkerDto | None = None
    variant: str | None = None


class EdgeDto(FrozenObject):
    source: str
    target: str
    label: str | None


class WorkflowDto(FrozenObject):
    id: str
    version: int
    status: Literal["draft", "tested", "deprecated"]
    description: str
    params: dict[str, WorkflowParamDto]
    diagram: str
    nodes: dict[str, WorkflowNodeDto]
    edges: tuple[EdgeDto, ...]
    inputs: tuple[str, ...] = ()
    outputs: tuple[str, ...] = ()


class RunStatsDto(FrozenObject):
    """Tasks built from this version: started (pinned), finished, and passed verify."""

    started: int
    finished: int
    passed: int
    failed_attempts: int


class RecordsDto(FrozenObject):
    """Pin files and run records one task holds for one workflow version."""

    pins: int
    runs: int


class BundleDto(FrozenObject):
    steps: tuple[str, ...]
    workflows: tuple[str, ...]
    outcome: Literal["exported", "imported", "unchanged"]
    added: tuple[str, ...] = ()
    content: str = ""


class IncompleteStepDto(FrozenObject):
    """A step definition that still lacks its prompt (and for a worker step its done_when check)."""

    node: str
    step: str
    missing: tuple[str, ...]


class WorkflowEntryDto(FrozenObject):
    workflow: WorkflowDto
    layer: str
    versions: tuple[int, ...]
    pinned_by: tuple[str, ...]
    needs_human: tuple[str, ...]
    missing_skills: tuple[str, ...]
    missing_agents: tuple[str, ...]
    warnings: tuple[str, ...]
    stats: RunStatsDto
    mermaid: str
    outcome: Literal["created", "saved", "versioned", "unchanged", "current", "valid", "promoted"]
    paths: tuple[str, ...] = ()
    incomplete_steps: tuple[IncompleteStepDto, ...] = ()
