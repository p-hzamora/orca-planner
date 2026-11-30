from dataclasses import dataclass

from plot.exceptions.planning_errors import WorkflowGate


@dataclass(frozen=True, slots=True, kw_only=True)
class TaskDefinition:
    id: str
    objective: str
    instructions: str
    inputs: tuple[str, ...]
    constraints: tuple[str, ...]
    outputs: tuple[str, ...]
    criteria: tuple[str, ...]
    requires: tuple[str, ...] = ()
    gui_checks: tuple[str, ...] = ()

    def validate(self) -> None:
        for name in ("id", "objective", "instructions"):
            if not getattr(self, name).strip():
                raise WorkflowGate(f"Task {self.id!r} needs {name}.")
        for name in ("inputs", "constraints", "outputs", "criteria", "requires", "gui_checks"):
            values = getattr(self, name)
            if (name in {"outputs", "criteria"} and not values) or any(
                not v.strip() for v in values
            ):
                raise WorkflowGate(f"Task {self.id!r} needs a complete {name} field.")
            if len(values) != len(set(values)):
                raise WorkflowGate(f"Task {self.id!r} repeats an entry in {name}.")


@dataclass(slots=True, kw_only=True)
class Task:
    definition: TaskDefinition
    delivered: dict[str, str] | None = None
