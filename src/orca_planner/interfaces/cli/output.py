import sys
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from orca_planner.exceptions.base import PlannerError
from orca_planner.interfaces.cli.responses import Response
from orca_planner.interfaces.cli.responses.envelopes import (
    ErrorDetail,
    ErrorResponse,
    SuccessResponse,
)

_json_mode = ContextVar("json_mode", default=False)


@contextmanager
def output_scope(machine: bool) -> Iterator[None]:
    token = _json_mode.set(machine)
    try:
        yield
    finally:
        _json_mode.reset(token)


def emit[T: Response](response: T, formatter: Callable[[T], str]) -> None:
    if _json_mode.get():
        sys.stdout.write(
            SuccessResponse(result=response).model_dump_json(serialize_as_any=True) + "\n"
        )
    else:
        sys.stdout.write(formatter(response).rstrip("\n") + "\n")


def emit_error(error: PlannerError) -> None:
    detail = ErrorDetail(
        code=error.error_code,
        title=error.__error_title__,
        message=error.message,
        metadata=error.metadata,
        next_steps=error.next_steps,
    )
    if _json_mode.get():
        sys.stdout.write(ErrorResponse(error=detail).model_dump_json() + "\n")
    else:
        lines = [f"error [{detail.code}]: {detail.message}"]
        lines.extend(f"  {key}: {value}" for key, value in detail.metadata.items())
        lines.extend(f"  next: {step}" for step in detail.next_steps)
        sys.stderr.write("\n".join(lines) + "\n")
