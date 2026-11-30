from plot.utils import FrozenObject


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


class EvidenceDto(FrozenObject):
    outputs: dict[str, str]
    criteria: dict[str, str]
    cases: dict[str, str] = {}
    gui: dict[str, str] = {}


class AttemptDto(FrozenObject):
    assignment: str
    worker: str
    generation: int
    evidence: EvidenceDto | None
    failure: str | None


class TaskDto(FrozenObject):
    definition: DefinitionDto
    blockers: tuple[str, ...]
    status: str
    attempts: tuple[AttemptDto, ...]
