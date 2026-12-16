from dataclasses import dataclass, field
from typing import Literal

from orca_planner.bounded_context.planning.domain.entities.worker_model import WorkerModel
from orca_planner.bounded_context.planning.domain.entities.worker_placement import (
    WorkerPlacement,
)
from orca_planner.bounded_context.planning.domain.entities.worker_preference import (
    WorkerPreference,
    with_default,
)
from orca_planner.exceptions.planning_errors import MissingWorkerModel, WorkflowGate


@dataclass(frozen=True, slots=True, kw_only=True)
class OptionalTool:
    """A skill, agent or tool the executor uses when it has it, and what to do otherwise."""

    kind: Literal["skill", "agent", "tool"]
    name: str
    use: str
    otherwise: str = ""


@dataclass(frozen=True, slots=True)
class Binding:
    """One input of a step, read from one output of one producing step."""

    step: str
    output: str


@dataclass(frozen=True, slots=True, kw_only=True)
class StepSpec:
    id: str
    objective: str
    instructions: str
    inputs: tuple[str, ...]
    constraints: tuple[str, ...]
    outputs: tuple[str, ...]
    criteria: tuple[str, ...]
    requires: tuple[str, ...] = ()
    gui_checks: tuple[str, ...] = ()
    # Set when the step runs a workflow step definition: the pinned definition, its resolved
    # parameters, the paths it may change or must not read, and the skills and agents it needs.
    step_definition: str | None = None
    params: dict[str, str] = field(default_factory=dict)
    writes: tuple[str, ...] = ()
    reads_forbidden: tuple[str, ...] = ()
    skills: tuple[str, ...] = ()
    agents: tuple[str, ...] = ()
    tools: tuple[str, ...] = ()
    optional: tuple[OptionalTool, ...] = ()
    # The node this step was split from, when an agent divided a step into several steps.
    split_from: str | None = None
    # The step definition's profile (review, research, verify): fixed text and limits for its brief.
    profile: str | None = None
    # None: each input comes from the nearest upstream step that produced it. A dict: every
    # input is read through it; an input absent from it is `request` or a plan import.
    bindings: dict[str, Binding] | None = None
    # Who should run the step (node over step definition); a suggestion, None when nothing
    # declares one.
    worker: WorkerPreference | None = None
    # Set when the step definition was chosen late: the role a node asked for and the variant it bound.
    role: str | None = None
    variant: str | None = None

    @property
    def step_definition_id(self) -> str | None:
        return self.step_definition.partition("@")[0] if self.step_definition else None

    def dispatch_worker(
        self, model: str | None, effort: str | None, default: WorkerPreference | None = None
    ) -> tuple[WorkerModel, str | None]:
        """The model and effort to launch with: a flag wins over the declared worker, and
        the declared worker over the project default (`[orca]` in config.toml).

        The declared effort is inherited only when the launch uses the declared model (no
        flag, nothing declared, or the flag equals the declared model after stripping), so a
        flag model never runs at another model's effort.

        Raises:
            MissingWorkerModel: If no model resolves; carries the legacy agent when stored.
            UnknownWorkerModel: If the chosen model has no known prefix, including a blank flag.
        """
        declared = with_default(self.worker, default)
        chosen = model if model is not None else (declared.model if declared else None)
        if chosen is None:
            raise MissingWorkerModel(self.id, declared.agent if declared else None)
        resolved = WorkerModel.parse(chosen)
        if effort is not None:
            return resolved, effort
        if (
            declared is None
            or model is None
            or declared.model is None
            or resolved.id == declared.model.strip()
        ):
            return resolved, declared.effort if declared else None
        return resolved, None

    def validate(self) -> None:
        for name in ("id", "objective", "instructions"):
            if not getattr(self, name).strip():
                raise WorkflowGate(f"Step {self.id!r} needs {name}.")
        for name in ("inputs", "constraints", "outputs", "criteria", "requires", "gui_checks"):
            values = getattr(self, name)
            if (name in {"outputs", "criteria"} and not values) or any(
                not v.strip() for v in values
            ):
                raise WorkflowGate(f"Step {self.id!r} needs a complete {name} field.")
            if len(values) != len(set(values)):
                raise WorkflowGate(f"Step {self.id!r} repeats an entry in {name}.")


@dataclass(frozen=True, slots=True, kw_only=True)
class Evidence:
    outputs: dict[str, str]
    criteria: dict[str, str]
    gui: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True, kw_only=True)
class Dispatch:
    marker: str
    name: str
    run: str
    repo: str | None = None
    agent: str
    model: str | None = None
    base: str | None
    effort: str | None = None
    # Top-level by default only so that dispatches saved before placement existed read as
    # they ran; a new dispatch always records its placement.
    placement: WorkerPlacement = WorkerPlacement.TOP_LEVEL
    remote_task: str | None = None
    dispatch_id: str | None = None
    workspace: str | None = None


@dataclass(slots=True, kw_only=True)
class Attempt:
    assignment: str
    worker: str
    generation: int
    evidence: Evidence | None = None
    failure: str | None = None
    dispatch: Dispatch | None = None


@dataclass(slots=True, kw_only=True)
class Step:
    spec: StepSpec
    generation: int = 1
    attempts: list[Attempt] = field(default_factory=list)
    # Set once the step is split: it then runs only through these child steps.
    children: tuple[str, ...] = ()
    split_reason: str | None = None

    @property
    def current(self) -> Attempt | None:
        if self.attempts and self.attempts[-1].generation == self.generation:
            return self.attempts[-1]
        return None

    @property
    def status(self) -> Literal["pending", "claimed", "failed", "completed"]:
        attempt = self.current
        if attempt is None:
            return "pending"
        if attempt.failure is not None:
            return "failed"
        return "completed" if attempt.evidence is not None else "claimed"

    @property
    def delivered(self) -> dict[str, str] | None:
        attempt = self.current
        return attempt.evidence.outputs if attempt and attempt.evidence else None

    def assigned(self, token: str) -> Attempt:
        attempt = self.current
        if attempt is None or attempt.assignment != token:
            raise WorkflowGate("Assignment is stale or belongs to a different worker.")
        return attempt
