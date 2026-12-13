"""Who a task would like to run it: an Orca agent id and an effort level. A suggestion only."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True, kw_only=True)
class WorkerPreference:
    agent: str | None = None
    effort: str | None = None
