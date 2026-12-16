"""What deleting a task removed, or would remove."""

from typing import Literal

from orca_planner.utils import FrozenObject


class DeletedTaskDto(FrozenObject):
    """Counts mean "removed by this call"; a repeat after a crash reports what was left."""

    task_id: str
    evidence_files: int
    pins: int
    runs: int
    outcome: Literal["deleted", "planned"]
