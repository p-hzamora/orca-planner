"""The opaque handle of one image read."""

import re
from dataclasses import dataclass

from orca_planner.exceptions.workflow_errors import InvalidReadHandle

_HANDLE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


@dataclass(frozen=True, slots=True)
class ReadHandle:
    """Names one image read; equal by value. The adapter that starts a read owns its format."""

    value: str

    def __post_init__(self) -> None:
        if not _HANDLE.fullmatch(self.value):
            raise InvalidReadHandle(self.value)
