from typing import Literal

from orca_planner.utils import FrozenObject


class ImportNodeDto(FrozenObject):
    key: str
    label: str
    kind: Literal["task", "decision", "approval"]


class ImportEdgeDto(FrozenObject):
    source: str
    target: str
    label: str | None


class ImportWarningDto(FrozenObject):
    code: str
    node: str | None
    message: str


class ImageImportDto(FrozenObject):
    workflow: str
    dry_run: bool
    # "svg", "vision:<provider>:<model>" or "diagram".
    reader: str
    mermaid: str
    nodes: tuple[ImportNodeDto, ...]
    edges: tuple[ImportEdgeDto, ...]
    warnings: tuple[ImportWarningDto, ...]
    # Saved step refs "<id>@1" in node order; empty on a dry run.
    steps: tuple[str, ...]
