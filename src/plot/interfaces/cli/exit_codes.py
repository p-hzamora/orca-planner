from enum import IntEnum

from plot.exceptions.base import InterfaceException, PlotError


class ExitCode(IntEnum):
    OK = 0
    FAILURE = 1
    USAGE = 2
    INTERRUPTED = 130


def exit_code_for(error: PlotError) -> ExitCode:
    return ExitCode.USAGE if isinstance(error, InterfaceException) else ExitCode.FAILURE
