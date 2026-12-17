"""The result of editing a task."""

from typing import Literal

from orca_planner.utils import FrozenObject


class EditedTaskDto(FrozenObject):
    id: str
    plan_id: str
    outcome: Literal["edited", "unchanged"]
    workflow: str | None
