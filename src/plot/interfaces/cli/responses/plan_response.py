from typing import Literal

from plot.interfaces.cli.responses import Response


class CaseResponse(Response):
    request: str
    design: str | None


class PlanResponse(Response):
    id: str
    request: str
    specification: str | None
    cases: tuple[CaseResponse, ...]
    pending_cases: tuple[int, ...]
    next_step: str
    outcome: Literal["saved", "unchanged", "current"]
