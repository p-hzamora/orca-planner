"""Project defaults for Orca dispatch, read from `[orca]` in `.orca-planner/config.toml`."""

from orca_planner.bounded_context.planning.application.dtos.task_dto import (
    WorkerPreferenceDto,
)
from orca_planner.bounded_context.planning.domain.entities.worker_placement import (
    WorkerPlacement,
)
from orca_planner.utils import FrozenObject


class CoordinatorDto(FrozenObject):
    """The agent, effort and model that run a plan or program coordinator."""

    agent: str | None
    effort: str | None
    model: str | None


class OrcaDefaultsDto(FrozenObject):
    """Used when a dispatch names no repo, base, agent or placement of its own.

    The agent and effort are the lowest layer of the worker choice: a dispatch flag wins over
    the workflow node, the node over the step, and the step over these defaults. The placement
    is where a dispatched worker starts, relative to the dispatcher's workspace.

    The `coordinator_*` keys configure the coordinator only and never affect `worker`.
    """

    repo: str | None = None
    base: str | None = None
    agent: str | None = None
    effort: str | None = None
    placement: WorkerPlacement = WorkerPlacement.CHILD
    coordinator_agent: str | None = None
    coordinator_effort: str | None = None
    coordinator_model: str | None = None

    @property
    def worker(self) -> WorkerPreferenceDto | None:
        if self.agent is None and self.effort is None:
            return None
        return WorkerPreferenceDto(agent=self.agent, effort=self.effort)

    @property
    def coordinator(self) -> CoordinatorDto:
        """The coordinator's choice, layered over the worker defaults.

        The agent falls back to `agent`. An explicit `coordinator_effort` wins; otherwise the
        inherited `effort` applies only when a `coordinator_model` is set. An explicit effort
        without a model is rejected elsewhere, so this never raises.
        """
        effort: str | None
        if self.coordinator_effort is not None:
            effort = self.coordinator_effort
        elif self.coordinator_model is not None:
            effort = self.effort
        else:
            effort = None
        return CoordinatorDto(
            agent=self.coordinator_agent or self.agent,
            effort=effort,
            model=self.coordinator_model,
        )
