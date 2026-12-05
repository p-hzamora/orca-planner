from typing import Literal

from plot.bounded_context.planning.application.dtos.task_dto import DefinitionDto
from plot.utils import FrozenObject


class NodeDto(FrozenObject):
    kind: Literal["task", "decision", "approval"]
    requires: tuple[str, ...]
    label: str = ""
    # Decision only: branch label -> nodes that branch leads to.
    branches: dict[str, tuple[str, ...]] = {}


class HarnessDto(FrozenObject):
    """A harness already parsed into plan terms, independent of its file syntax."""

    nodes: dict[str, NodeDto]
    tasks: dict[str, DefinitionDto]
