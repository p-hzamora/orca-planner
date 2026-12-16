"""The record of a coordinator workspace started for a plan or a program."""

from typing import Literal

from orca_planner.utils import FrozenObject

SubjectKind = Literal["plan", "program"]
Backend = Literal["file", "sqlite"]


class WorkspaceReceiptDto(FrozenObject):
    """Field order is the key order of the JSON receipt.

    A receipt saved by `program bind` has no agent or repo (null), `launched` false and the
    template `bound`: orca-planner opened nothing.
    """

    kind: SubjectKind
    subject: str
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
