"""A `branch@sha` pointer to a commit, parsed from evidence text."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

COMMIT_PATTERN: Final = re.compile(
    r"^(?P<branch>[^\s@~^:?*\[\\/.][^\s@~^:?*\[\\]*)@(?P<commit>[0-9a-f]{7,40})$"
)


@dataclass(frozen=True, slots=True)
class CommitReference:
    """A commit named by the branch that holds it and its abbreviated or full sha."""

    branch: str
    commit: str

    @classmethod
    def parse(cls, text: str) -> CommitReference | None:
        """The reference when the whole stripped text is `branch@sha`, else None."""
        match = COMMIT_PATTERN.fullmatch(text.strip())
        if match is None:
            return None
        return cls(match["branch"], match["commit"])
