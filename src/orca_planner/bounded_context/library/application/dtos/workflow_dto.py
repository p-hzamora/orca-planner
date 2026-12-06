from typing import Literal

from orca_planner.utils import FrozenObject


class WorkflowParamDto(FrozenObject):
    type: Literal["bool", "str"]
    default: str | None
    description: str


class WorkflowNodeDto(FrozenObject):
    kind: Literal["task", "decision", "approval"]
    label: str
    uses: str
    with_params: dict[str, str]
    resolve: str | None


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


class WorkflowEntryDto(FrozenObject):
    workflow: WorkflowDto
    layer: str
    versions: tuple[int, ...]
    pinned_by: tuple[str, ...]
    needs_human: tuple[str, ...]
    missing_skills: tuple[str, ...]
    missing_agents: tuple[str, ...]
    warnings: tuple[str, ...]
    mermaid: str
    outcome: Literal["created", "saved", "versioned", "unchanged", "current", "valid"]
