"""Project defaults for Orca dispatch, read from `[orca]` in `.orca-planner/config.toml`."""

from orca_planner.bounded_context.planning.application.dtos.task_dto import (
    WorkerPreferenceDto,
)
from orca_planner.utils import FrozenObject


class OrcaDefaultsDto(FrozenObject):
    """Used when a dispatch names no repo, base or agent of its own.

    The agent and effort are the lowest layer of the worker choice: a dispatch flag wins over
    the workflow node, the node over the step, and the step over these defaults.
    """

    repo: str | None = None
    base: str | None = None
    agent: str | None = None
    effort: str | None = None

    @property
    def worker(self) -> WorkerPreferenceDto | None:
        if self.agent is None and self.effort is None:
            return None
        return WorkerPreferenceDto(agent=self.agent, effort=self.effort)
