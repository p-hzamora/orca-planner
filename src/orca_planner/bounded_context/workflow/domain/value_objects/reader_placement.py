"""Where the worker that reads an image runs, relative to the caller's workspace."""

from enum import StrEnum


class ReaderPlacement(StrEnum):
    CHILD = "child"
    CURRENT = "current"
    TOP_LEVEL = "top-level"

    @property
    def needs_repo(self) -> bool:
        """Whether a repo is needed to start the worker: only a top-level worktree."""
        return self is ReaderPlacement.TOP_LEVEL

    @property
    def opens_worktree(self) -> bool:
        """Whether the worker gets a worktree of its own, to be removed when the read ends."""
        return self is not ReaderPlacement.CURRENT
