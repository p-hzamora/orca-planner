from typing import Literal

from orca_planner.interfaces.cli.responses import Response


class DeletedPlanResponse(Response):
    """What a delete removed. Counts mean "removed by this call"."""

    plan_id: str
    evidence_files: int
    pins: int
    runs: int
    outcome: Literal["deleted"]
