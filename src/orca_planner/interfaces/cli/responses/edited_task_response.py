from typing import Literal

from orca_planner.interfaces.cli.responses import Response


class EditedTaskResponse(Response):
    id: str
    plan_id: str
    outcome: Literal["edited", "unchanged"]
    workflow: str | None
