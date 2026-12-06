from typing import Literal

from pydantic import JsonValue

from orca_planner.interfaces.cli.responses import Response


class SuccessResponse[T: Response](Response):
    ok: Literal[True] = True
    result: T


class ErrorDetail(Response):
    code: str
    title: str
    message: str
    metadata: dict[str, JsonValue]
    next_steps: tuple[str, ...]


class ErrorResponse(Response):
    ok: Literal[False] = False
    error: ErrorDetail
