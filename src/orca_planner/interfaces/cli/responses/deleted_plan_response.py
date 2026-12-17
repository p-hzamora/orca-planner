from typing import Literal

from orca_planner.interfaces.cli.responses import Response


class DeletedPlanResponse(Response):
    """What a plan delete removed. Counts mean "removed by this call"."""

    plan_id: str
    tasks: int
    links: int
    evidence_files: int
    pins: int
    runs: int
    receipt: bool
    outcome: Literal["deleted"]
