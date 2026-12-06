from enum import IntEnum

from orca_planner.exceptions.base import InterfaceException, PlannerError


class ExitCode(IntEnum):
    OK = 0
    FAILURE = 1
    USAGE = 2
    INTERRUPTED = 130


def exit_code_for(error: PlannerError) -> ExitCode:
    return ExitCode.USAGE if isinstance(error, InterfaceException) else ExitCode.FAILURE
