from dataclasses import dataclass, field
from typing import Literal

from orca_planner.exceptions.planning_errors import WorkflowGate


@dataclass(slots=True, kw_only=True)
class Gate:
    """A decision or approval node. Branch labels map to the nodes each one leads to."""

    kind: Literal["decision", "approval"]
    requires: tuple[str, ...] = ()
    branches: dict[str, tuple[str, ...]] = field(default_factory=dict)
    resolution: str | None = None
    # Cosmetic Mermaid node label; empty for plans saved before labels existed.
    label: str = ""

    @property
    def options(self) -> tuple[str, ...]:
        return ("approved",) if self.kind == "approval" else tuple(self.branches)

    def same_shape(self, other: Gate) -> bool:
        return (self.kind, self.requires, self.branches) == (
            other.kind,
            other.requires,
            other.branches,
        )

    def resolve(self, branch: str) -> bool:
        if branch not in self.options:
            raise WorkflowGate(f"Choose one of {list(self.options)}, not {branch!r}.")
        if self.resolution == branch:
            return False
        if self.resolution is not None:
            raise WorkflowGate(f"Already resolved as {self.resolution!r}.")
        self.resolution = branch
        return True

    def drops(self, target: str) -> bool:
        """Whether the chosen branch leaves out the edge to this target."""
        return (
            self.kind == "decision"
            and self.resolution is not None
            and target not in self.branches[self.resolution]
        )
