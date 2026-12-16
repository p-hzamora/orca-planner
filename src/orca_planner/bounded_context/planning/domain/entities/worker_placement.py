"""Where Orca starts a dispatched worker: nested in the current workspace, in it, or at the root."""

from enum import StrEnum

from orca_planner.exceptions.planning_errors import InvalidPlacement


class WorkerPlacement(StrEnum):
    """The workspace a dispatched worker runs in, relative to the dispatcher's workspace.

    The Orca selector each value maps to is an adapter concern and does not live here.
    """

    CHILD = "child"
    CURRENT = "current"
    TOP_LEVEL = "top-level"

    @classmethod
    def parse(cls, value: str) -> "WorkerPlacement":
        """Read a placement from its text form.

        Args:
            value: One of ``child``, ``current`` or ``top-level``.

        Returns:
            The matching placement.

        Raises:
            InvalidPlacement: If the value names no placement.
        """
        try:
            return cls(value)
        except ValueError:
            raise InvalidPlacement(value) from None

    @property
    def needs_repo(self) -> bool:
        """Whether Orca needs a repo to start the worker: only a top-level worktree does."""
        return self is WorkerPlacement.TOP_LEVEL

    @property
    def accepts_creation_flags(self) -> bool:
        """Whether the worker gets a new worktree, so creation flags such as a base apply."""
        return self is not WorkerPlacement.CURRENT
