"""What deleting a plan removed, or would remove."""

from typing import Literal

from orca_planner.utils import FrozenObject


class DeletedPlanDto(FrozenObject):
    """Counts mean "removed by this call"; a repeat after a crash reports what was left."""

    plan_id: str
    tasks: int
    links: int
    evidence_files: int
    pins: int
    runs: int
    receipt: bool
    outcome: Literal["deleted", "planned"]
