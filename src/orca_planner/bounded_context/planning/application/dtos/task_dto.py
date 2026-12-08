from orca_planner.utils import FrozenObject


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
    split_from: str | None = None
    profile: str | None = None


class EvidenceDto(FrozenObject):
    outputs: dict[str, str]
    criteria: dict[str, str]
    gui: dict[str, str] = {}


class DispatchDto(FrozenObject):
    marker: str
    run: str
    repo: str
    agent: str
    base: str | None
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
