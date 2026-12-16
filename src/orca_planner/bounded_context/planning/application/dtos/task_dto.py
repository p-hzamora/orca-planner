from typing import Literal

from pydantic import Field

from orca_planner.bounded_context.planning.domain.entities.task import (
    Binding,
    OptionalTool,
    TaskDefinition,
)
from orca_planner.bounded_context.planning.domain.entities.worker_placement import (
    WorkerPlacement,
)
from orca_planner.bounded_context.planning.domain.entities.worker_preference import (
    WorkerPreference,
)
from orca_planner.utils import FrozenObject


class OptionalToolDto(FrozenObject):
    kind: Literal["skill", "agent", "tool"]
    name: str
    use: str
    otherwise: str = ""


class BindingDto(FrozenObject):
    task: str
    output: str

    def to_binding(self) -> Binding:
        return Binding(task=self.task, output=self.output)


class WorkerPreferenceDto(FrozenObject):
    model: str | None = None
    effort: str | None = None
    # Read-only legacy field; left out of every dump when None.
    agent: str | None = Field(default=None, exclude_if=lambda value: value is None)

    def to_preference(self) -> WorkerPreference:
        """Maps model, effort and the legacy agent (lossless; no silent drop)."""
        return WorkerPreference(model=self.model, effort=self.effort, agent=self.agent)


class DefinitionDto(FrozenObject):
    id: str
    objective: str
    instructions: str
    inputs: tuple[str, ...]
    constraints: tuple[str, ...]
    outputs: tuple[str, ...]
    criteria: tuple[str, ...]
    requires: tuple[str, ...] = ()
    gui_checks: tuple[str, ...] = ()
    step: str | None = None
    params: dict[str, str] = {}
    writes: tuple[str, ...] = ()
    reads_forbidden: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()
    agents: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    optional: tuple[OptionalToolDto, ...] = ()
    split_from: str | None = None
    profile: str | None = None
    bindings: dict[str, BindingDto] | None = None
    worker: WorkerPreferenceDto | None = None
    role: str | None = None
    variant: str | None = None

    def definition(self) -> TaskDefinition:
        fields = self.model_dump(exclude={"optional", "bindings", "worker"})
        optional = tuple(OptionalTool(**t.model_dump()) for t in self.optional)
        bindings = (
            None
            if self.bindings is None
            else {name: b.to_binding() for name, b in self.bindings.items()}
        )
        worker = None if self.worker is None else self.worker.to_preference()
        return TaskDefinition(**fields, optional=optional, bindings=bindings, worker=worker)


class EvidenceDto(FrozenObject):
    outputs: dict[str, str]
    criteria: dict[str, str]
    gui: dict[str, str] = {}


class DispatchDto(FrozenObject):
    marker: str
    name: str
    run: str
    repo: str | None = None
    agent: str
    model: str | None = None
    base: str | None
    effort: str | None = None
    placement: WorkerPlacement = WorkerPlacement.TOP_LEVEL
    remote_task: str | None
    dispatch_id: str | None
    workspace: str | None


class AttemptDto(FrozenObject):
    assignment: str
    worker: str
    generation: int
    evidence: EvidenceDto | None
    failure: str | None
    dispatch: DispatchDto | None


class TaskDto(FrozenObject):
    definition: DefinitionDto
    blockers: tuple[str, ...]
    status: str
    attempts: tuple[AttemptDto, ...]
    children: tuple[str, ...] = ()
    split_reason: str | None = None
