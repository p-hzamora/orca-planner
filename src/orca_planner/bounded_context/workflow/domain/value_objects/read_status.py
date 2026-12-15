"""Where an image read stands."""

from enum import StrEnum


class ReadStatus(StrEnum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
