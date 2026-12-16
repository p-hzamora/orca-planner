"""A link: the only record of a relation between two tasks of a plan."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final

type JsonValue = str | int | float | bool | None | list["JsonValue"] | dict[str, "JsonValue"]


class LinkMode(StrEnum):
    """When a link releases its consumer task."""

    AFTER_OUTPUT = "after-output"
    AFTER_TASK = "after-task"


DEFAULT_LINK_MODE: Final = LinkMode.AFTER_OUTPUT


@dataclass(frozen=True, slots=True, kw_only=True)
class Link:
    """Task `to_task` follows task `from_task`.

    Attributes:
        from_task: The producing task.
        to_task: The consuming task.
        outputs: Output names the consumer takes from the producer.
        mode: `after-output` waits only for the steps that need a listed output;
            `after-task` waits until the whole producer task is finished.
        metadata: Free-form data carried with the link and never interpreted.
    """

    from_task: str
    to_task: str
    outputs: tuple[str, ...] = ()
    mode: LinkMode = DEFAULT_LINK_MODE
    metadata: Mapping[str, JsonValue] = field(default_factory=dict, hash=False)
