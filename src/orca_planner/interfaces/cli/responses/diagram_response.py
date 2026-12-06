from orca_planner.interfaces.cli.responses import Response


class ValidationResponse(Response):
    valid: bool
    tasks: tuple[str, ...]
    decisions: tuple[str, ...]
    approvals: tuple[str, ...]
