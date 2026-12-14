"""What a reader found in a picture or a flowchart text, before it becomes a workflow."""

from dataclasses import dataclass
from enum import StrEnum


class ShapeKind(StrEnum):
    TASK = "task"
    DECISION = "decision"
    APPROVAL = "approval"
    TERMINAL = "terminal"
    UNKNOWN = "unknown"


class WarningCode(StrEnum):
    UNKNOWN_SHAPE = "unknown_shape"
    UNLABELLED_BRANCH = "unlabelled_branch"
    DUPLICATE_BRANCH_LABEL = "duplicate_branch_label"
    # A label on a task edge, or an approval label that is not approved or rejected.
    BRANCH_LABEL_DROPPED = "branch_label_dropped"
    # Fewer than two branches: the decision is kept as a task.
    DECISION_DEMOTED = "decision_demoted"
    # Dangling, self, duplicate, or closing a cycle.
    EDGE_DROPPED = "edge_dropped"
    LABEL_ADJUSTED = "label_adjusted"
    # The key stands in as the label.
    LABEL_MISSING = "label_missing"
    # A valid SVG with no shapes: rasterised and sent to the vision reader.
    SVG_FALLBACK = "svg_fallback"
    # A malformed provider reply, treated as an empty diagram.
    VISION_REPLY_INVALID = "vision_reply_invalid"
    # Dry run only.
    WORKFLOW_ID_TAKEN = "workflow_id_taken"


@dataclass(frozen=True, slots=True)
class ExtractedNode:
    id: str
    label: str
    shape: ShapeKind


@dataclass(frozen=True, slots=True)
class ExtractedEdge:
    source: str
    target: str
    label: str | None = None


@dataclass(frozen=True, slots=True)
class ImportWarning:
    code: WarningCode
    node: str | None
    message: str


@dataclass(frozen=True, slots=True)
class ExtractedDiagram:
    nodes: tuple[ExtractedNode, ...] = ()
    edges: tuple[ExtractedEdge, ...] = ()
    warnings: tuple[ImportWarning, ...] = ()

    @property
    def is_empty(self) -> bool:
        """No node that is not a start or end marker."""
        return all(node.shape is ShapeKind.TERMINAL for node in self.nodes)
