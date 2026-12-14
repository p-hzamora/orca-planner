"""What planning needs from the workflow store, in planning's own terms."""

from typing import Literal, Protocol

from orca_planner.bounded_context.planning.application.dtos.brief_dto import (
    BriefDto,
    DecisionBriefDto,
)
from orca_planner.bounded_context.planning.application.dtos.task_dto import (
    BindingDto,
    DefinitionDto,
    WorkerPreferenceDto,
)
from orca_planner.bounded_context.planning.domain.entities.gate import Gate
from orca_planner.bounded_context.planning.domain.entities.task import Binding
from orca_planner.utils import FrozenObject


class GateSpecDto(FrozenObject):
    kind: Literal["decision", "approval"]
    requires: tuple[str, ...]
    branches: dict[str, tuple[str, ...]] = {}
    label: str = ""
    resolution: str | None = None
    # Who settles the gate: a workflow rule, a person, or an agent from a decision brief.
    decider: Literal["rule", "person", "agent"] = "person"
    step: str | None = None
    objective: str = ""
    instructions: str = ""
    loops: dict[str, tuple[str, ...]] = {}
    when: dict[str, str] = {}
    max_loops: int = 3
    worker: WorkerPreferenceDto | None = None

    def to_gate(self) -> Gate:
        fields = self.model_dump(exclude={"worker"})
        worker = None if self.worker is None else self.worker.to_preference()
        return Gate(**fields, worker=worker)


class IncompleteStepDto(FrozenObject):
    """A step the workflow runs that still lacks its prompt (planning's own copy)."""

    node: str
    step: str
    missing: tuple[str, ...]


class CompiledWorkflowDto(FrozenObject):
    """A workflow version turned into plan tasks and gates, with its parameters resolved."""

    ref: str
    params: dict[str, str]
    tasks: tuple[DefinitionDto, ...]
    gates: dict[str, GateSpecDto]
    # Nested workflow instances, path -> "id@v"; empty unless the workflow uses workflows.
    instances: dict[str, str] = {}
    # Global-context names -> producers; None unless the workflow uses workflows.
    exports: dict[str, tuple[BindingDto, ...]] | None = None
    # Steps with no prompt yet, by flat node id; reported here, refused by the handler.
    incomplete_steps: tuple[IncompleteStepDto, ...] = ()

    def pins(self) -> tuple[str, ...]:
        """Top ref first, then every distinct nested ref, in path order."""
        return tuple(dict.fromkeys([self.ref, *self.instances.values()]))

    def to_exports(self) -> dict[str, tuple[Binding, ...]] | None:
        if self.exports is None:
            return None
        return {n: tuple(b.to_binding() for b in bs) for n, bs in self.exports.items()}


class RunDto(FrozenObject):
    plan_id: str
    finished: bool
    verified: bool
    failed_attempts: int


class ReleasedDto(FrozenObject):
    """Pin files and run records of one plan and one workflow version."""

    pins: int = 0
    runs: int = 0


class IWorkflowCatalog(Protocol):
    def compile(self, ref: str, params: dict[str, str]) -> CompiledWorkflowDto: ...

    def pin(self, ref: str, plan_id: str) -> None:
        """Record that a plan uses this exact workflow version, freezing it."""
        ...

    def record_run(self, ref: str, run: RunDto) -> None:
        """Record how a plan built from this workflow version ended."""
        ...

    def holds(self, ref: str, plan_id: str) -> ReleasedDto:
        """What release would remove. Changes nothing."""
        ...

    def release(self, ref: str, plan_id: str) -> ReleasedDto:
        """Remove this plan's pin and run records of this exact version, in every store root.

        Returns the files that existed at that moment.
        """
        ...


class IBriefRenderer(Protocol):
    def render(self, brief: BriefDto) -> str: ...

    def render_decision(self, brief: DecisionBriefDto) -> str: ...
