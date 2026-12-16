"""One entry of a task's append-only transition log."""

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True, kw_only=True)
class TaskEvent:
    kind: str
    node: str | None = None
    detail: dict[str, str] = field(default_factory=dict)
