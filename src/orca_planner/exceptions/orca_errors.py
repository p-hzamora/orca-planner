"""Technical errors of the shared Orca kernel, free of any bounded context."""

from orca_planner.exceptions.base import InfrastructureException


class OrcaCommandFailed(InfrastructureException):
    """An Orca command could not run or did not answer ok.

    The reason is one of ``launch``, ``timeout``, ``invalid_json``, ``not_ok`` or ``no_result``.
    """

    __error_code__ = "orca_command_failed"
    next_steps = ("Check that Orca is running, then run the command again.",)

    def __init__(self, message: str, reason: str) -> None:
        super().__init__(message, {"reason": reason})
        self.reason = reason
