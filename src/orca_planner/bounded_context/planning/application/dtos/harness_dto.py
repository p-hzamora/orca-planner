from typing import Literal

from orca_planner.bounded_context.planning.application.dtos.step_dto import StepSpecDto
from orca_planner.utils import FrozenObject


class NodeDto(FrozenObject):
    kind: Literal["task", "decision", "approval"]
    requires: tuple[str, ...]
    label: str = ""
    # Decision only: branch label -> nodes that branch leads to.
    branches: dict[str, tuple[str, ...]] = {}


class HarnessDto(FrozenObject):
    """A harness already parsed into task terms, independent of its file syntax."""

    nodes: dict[str, NodeDto]
    steps: dict[str, StepSpecDto]
