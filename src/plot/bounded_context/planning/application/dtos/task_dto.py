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


class TaskDto(FrozenObject):
    definition: DefinitionDto
    blockers: tuple[str, ...]
