"""What planning needs from the step and workflow library, in planning's own terms."""

from typing import Literal, Protocol

from orca_planner.bounded_context.planning.application.dtos.brief_dto import BriefDto
from orca_planner.bounded_context.planning.application.dtos.task_dto import DefinitionDto
from orca_planner.utils import FrozenObject


class GateSpecDto(FrozenObject):
    kind: Literal["decision", "approval"]
    requires: tuple[str, ...]
    branches: dict[str, tuple[str, ...]] = {}
    label: str = ""
    resolution: str | None = None


class CompiledWorkflowDto(FrozenObject):
    """A workflow version turned into plan tasks and gates, with its parameters resolved."""

    ref: str
    params: dict[str, str]
    tasks: tuple[DefinitionDto, ...]
    gates: dict[str, GateSpecDto]


class IWorkflowCatalog(Protocol):
    def compile(self, ref: str, params: dict[str, str]) -> CompiledWorkflowDto: ...

    def pin(self, ref: str, plan_id: str) -> None:
        """Record that a plan uses this exact workflow version, freezing it."""
        ...


class IBriefRenderer(Protocol):
    def render(self, brief: BriefDto) -> str: ...
