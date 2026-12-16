"""The record of a coordinator workspace started for a plan."""

from typing import Literal

from orca_planner.utils import FrozenObject

Backend = Literal["file", "sqlite"]


class WorkspaceReceiptDto(FrozenObject):
    """Field order is the key order of the JSON receipt.

    A receipt saved by `plan bind` has no agent or repo (null), `launched` false and the
    template `bound`: orca-planner opened nothing.
    """

    plan_id: str
    name: str
    worktree: str
    terminal: str | None = None
    store: str
    project: str
    backend: Backend
    agent: str | None = None
    effort: str | None = None
    model: str | None = None
    repo: str | None = None
    launched: bool
    template: str
    created_at: str
