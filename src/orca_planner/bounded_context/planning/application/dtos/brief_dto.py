from collections.abc import Mapping

from orca_planner.bounded_context.planning.application.dtos.step_dto import (
    StepSpecDto,
    WorkerPreferenceDto,
)
from orca_planner.bounded_context.planning.domain.entities.commit_reference import (
    CommitReference,
)
from orca_planner.bounded_context.planning.domain.entities.task import Task
from orca_planner.utils import FrozenObject


class CommitDto(FrozenObject):
    """A `branch@sha` pointer to a commit."""

    branch: str
    commit: str


def to_commit_dto(reference: CommitReference) -> CommitDto:
    return CommitDto(branch=reference.branch, commit=reference.commit)


def _upstream_commits(
    upstream: Mapping[str, Mapping[str, str]],
) -> dict[str, dict[str, CommitDto]]:
    """Upstream outputs that parse as `branch@sha`, by step id then output name."""
    commits: dict[str, dict[str, CommitDto]] = {}
    for step_id, outputs in upstream.items():
        found = {
            name: to_commit_dto(reference)
            for name, value in outputs.items()
            if (reference := CommitReference.parse(value)) is not None
        }
        if found:
            commits[step_id] = found
    return commits


class BriefDto(FrozenObject):
    task_id: str
    request: str
    step: StepSpecDto
    upstream_outputs: dict[str, dict[str, str]]
    # Declared step inputs, each taken from the nearest upstream task that produced it.
    inputs: dict[str, str] = {}
    # Inputs another task of the plan handed over: name -> "TASK:STEP" that produced it.
    imports: dict[str, str] = {}
    # Earlier conclusions recalled from memory, for the plan step.
    prior_conclusions: tuple[str, ...] = ()
    # The executor brief in the fixed section layout.
    content: str = ""
    warnings: tuple[str, ...] = ()
    # "id@version" of the sub-workflow a step of a composed task belongs to.
    instance: str | None = None
    # Upstream outputs that name a commit as `branch@sha`: step id -> output name -> commit.
    upstream_commits: dict[str, dict[str, CommitDto]] = {}

    @classmethod
    def from_task(cls, task: Task, key: str) -> "BriefDto":
        upstream = task.brief_inputs(key)
        return cls(
            task_id=task.id,
            request=task.request,
            step=StepSpecDto.model_validate(task.steps[key].spec),
            upstream_outputs=upstream,
            inputs=task.artifacts(key),
            instance=task.instance_of(key),
            upstream_commits=_upstream_commits(upstream),
        )


class DecisionBriefDto(FrozenObject):
    """What an agent needs to make one decision of a task, and the brief built from it."""

    task_id: str
    request: str
    node: str
    label: str
    step_definition: str | None
    objective: str
    instructions: str
    decider: str
    branches: dict[str, tuple[str, ...]]
    resolution: str | None
    upstream_outputs: dict[str, dict[str, str]]
    loops: dict[str, tuple[str, ...]] = {}
    when: dict[str, str] = {}
    rounds: int = 0
    max_loops: int = 3
    content: str = ""
    instance: str | None = None
    worker: WorkerPreferenceDto | None = None

    @classmethod
    def from_task(cls, task: Task, key: str) -> "DecisionBriefDto":
        upstream = task.decision_inputs(key)
        gate = task.gates[key]
        return cls(
            task_id=task.id,
            request=task.request,
            node=key,
            label=gate.label or key,
            step_definition=gate.step_definition,
            objective=gate.objective,
            instructions=gate.instructions,
            decider=gate.decider,
            branches=dict(gate.branches),
            loops=dict(gate.loops),
            when=dict(gate.when),
            rounds=gate.rounds,
            max_loops=gate.max_loops,
            resolution=gate.resolution,
            upstream_outputs=upstream,
            instance=task.instance_of(key),
            worker=None if gate.worker is None else WorkerPreferenceDto.model_validate(gate.worker),
        )
