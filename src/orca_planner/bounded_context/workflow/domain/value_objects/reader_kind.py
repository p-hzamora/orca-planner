"""The ways an image can be read, and the setting that chooses one."""

from enum import StrEnum


class ReaderKind(StrEnum):
    WORKER = "worker"
    API = "api"
    NONE = "none"


class ReaderSetting(StrEnum):
    """The reader a user may configure explicitly."""

    WORKER = "worker"
    API = "api"
