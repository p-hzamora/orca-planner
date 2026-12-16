from orca_planner.interfaces.cli.responses import Response
from orca_planner.interfaces.cli.responses.task_response import (
    StepSpecResponse,
    WorkerPreferenceResponse,
)


class CommitResponse(Response):
    branch: str
    commit: str


class BriefResponse(Response):
    task_id: str
    request: str
    step: StepSpecResponse
    upstream_outputs: dict[str, dict[str, str]]
    upstream_commits: dict[str, dict[str, CommitResponse]] = {}
    inputs: dict[str, str]
    imports: dict[str, str] = {}
    prior_conclusions: tuple[str, ...]
    content: str
    warnings: tuple[str, ...]
    instance: str | None = None


class DecisionBriefResponse(Response):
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
    content: str
    loops: dict[str, tuple[str, ...]] = {}
    when: dict[str, str] = {}
    rounds: int = 0
    max_loops: int = 3
    instance: str | None = None
    worker: WorkerPreferenceResponse | None = None
