"""The record of a coordinator workspace started for a plan or a program."""

from typing import Literal

from orca_planner.utils import FrozenObject

SubjectKind = Literal["plan", "program"]
Backend = Literal["file", "sqlite"]


class WorkspaceReceiptDto(FrozenObject):
    """Field order is the key order of the JSON receipt."""

    kind: SubjectKind
    subject: str
    name: str
    worktree: str
    terminal: str | None = None
    store: str
    project: str
    backend: Backend
    agent: str
    effort: str | None = None
    model: str | None = None
    repo: str
    launched: bool
    template: str
    created_at: str
