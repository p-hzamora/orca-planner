from orca_planner.interfaces.cli.responses import Response


class ValidationResponse(Response):
    valid: bool
    steps: tuple[str, ...]
    decisions: tuple[str, ...]
    approvals: tuple[str, ...]
