from orca_planner.interfaces.cli.responses import Response
from orca_planner.interfaces.cli.responses.plan_response import (
    DefinitionResponse,
    WorkerPreferenceResponse,
)


class CommitResponse(Response):
    branch: str
    commit: str


class BriefResponse(Response):
    plan_id: str
    request: str
    task: DefinitionResponse
    upstream_outputs: dict[str, dict[str, str]]
    upstream_commits: dict[str, dict[str, CommitResponse]] = {}
    inputs: dict[str, str]
    imports: dict[str, str] = {}
    prior_conclusions: tuple[str, ...]
    content: str
    warnings: tuple[str, ...]
    instance: str | None = None


class DecisionBriefResponse(Response):
    plan_id: str
    request: str
    node: str
    label: str
    step: str | None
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
