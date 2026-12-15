"""Project defaults for Orca dispatch, read from `[orca]` in `.orca-planner/config.toml`."""

from orca_planner.bounded_context.planning.application.dtos.task_dto import (
    WorkerPreferenceDto,
)
from orca_planner.bounded_context.planning.domain.entities.worker_model import WorkerModel
from orca_planner.bounded_context.planning.domain.entities.worker_placement import (
    WorkerPlacement,
)
from orca_planner.utils import FrozenObject


class CoordinatorDto(FrozenObject):
    """The model, derived agent and effort that run a plan or program coordinator."""

    model: str | None
    agent: str | None
    effort: str | None


class OrcaDefaultsDto(FrozenObject):
    """Used when a dispatch names no repo, base, model or placement of its own.

    `model` and `effort` are the lowest layer of the worker choice: a dispatch flag wins over
    the workflow node, the node over the step, and the step over these defaults. The placement
    is where a dispatched worker starts, relative to the dispatcher's workspace.

    The `coordinator_*` keys configure the coordinator only and never affect `worker`.
    """

    repo: str | None = None
    base: str | None = None
    model: str | None = None
    effort: str | None = None
    placement: WorkerPlacement = WorkerPlacement.CHILD
    coordinator_model: str | None = None
    coordinator_effort: str | None = None

    @property
    def worker(self) -> WorkerPreferenceDto | None:
        """WorkerPreferenceDto(model, effort), or None when both are unset."""
        if self.model is None and self.effort is None:
            return None
        return WorkerPreferenceDto(model=self.model, effort=self.effort)

    @property
    def coordinator(self) -> CoordinatorDto:
        """The coordinator's choice: `coordinator_*` over the worker defaults.

        Raises:
            UnknownWorkerModel: Only for a hand-built DTO. Through the CLI the settings load
                already refused it.
        """
        model = self.coordinator_model or self.model
        effort = self.coordinator_effort or self.effort
        if model is None:
            return CoordinatorDto(model=None, agent=None, effort=effort)
        resolved = WorkerModel.parse(model)
        return CoordinatorDto(model=resolved.id, agent=resolved.agent, effort=effort)
