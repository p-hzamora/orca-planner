from typing import Literal

from orca_planner.interfaces.cli.responses import Response


class DeletedTaskResponse(Response):
    """What a delete removed. Counts mean "removed by this call"."""

    task_id: str
    evidence_files: int
    pins: int
    runs: int
    outcome: Literal["deleted"]
