"""Where Orca places a new worker, and the selector Orca uses for each placement."""

from enum import StrEnum


class OrcaPlacement(StrEnum):
    CHILD = "child"
    CURRENT = "current"
    TOP_LEVEL = "top-level"

    @property
    def needs_repo(self) -> bool:
        """Whether Orca needs a repo to start the worker: only a top-level worktree does."""
        return self is OrcaPlacement.TOP_LEVEL

    @property
    def accepts_creation_flags(self) -> bool:
        """Whether the worker gets a new worktree, so creation flags such as a base apply."""
        return self is not OrcaPlacement.CURRENT


_SELECTORS: dict[OrcaPlacement, str] = {
    OrcaPlacement.CHILD: "new-child",
    OrcaPlacement.CURRENT: "current",
    OrcaPlacement.TOP_LEVEL: "new-top-level",
}


def placement_selector(placement: OrcaPlacement) -> str:
    """The Orca ``--worktree`` selector for a placement."""
    return _SELECTORS[placement]
