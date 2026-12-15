"""Runs one Orca command and reads its JSON answer. The only place that builds Orca argv."""

import asyncio
import json
import os
import sys
from typing import Any, Literal

from orca_planner.exceptions.orca_errors import OrcaCommandFailed
from orca_planner.utils import FrozenObject

type OrcaArea = Literal["orchestration", "worktree"]

DEFAULT_TIMEOUT_SECONDS = 180


class OrcaReply(FrozenObject):
    """One Orca answer, kept whether or not Orca reported success."""

    returncode: int
    ok: bool
    body: dict[str, Any] | None


def executable() -> str:
    if override := os.environ.get("ORCA_CLI_COMMAND"):
        return override
    if os.environ.get("ORCA_DEV_REPO_ROOT"):
        return "orca-dev"
    if sys.platform.startswith("linux") and not os.environ.get("ORCA_TERMINAL_HANDLE"):
        return "orca-ide"
    return "orca"


async def run_orca(
    area: OrcaArea,
    *args: str,
    stdin: str | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> OrcaReply:
    """Run one Orca command and return its reply, even when Orca reports a failure.

    Raises:
        OrcaCommandFailed: With reason ``launch``, ``timeout`` or ``invalid_json`` when Orca
            cannot be launched, times out or prints no JSON object.
    """
    try:
        process = await asyncio.create_subprocess_exec(
            executable(),
            area,
            *args,
            # Pin every call to this machine's Orca, whatever ORCA_ENVIRONMENT selects, so
            # the Run, its Tasks and its workers are always looked up in the same place.
            "--environment",
            "local",
            "--json",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
    except OSError as error:
        raise OrcaCommandFailed(f"Cannot launch Orca: {error}", "launch") from error
    try:
        stdout, stderr = await asyncio.wait_for(
            process.communicate(stdin.encode() if stdin is not None else None), timeout=timeout
        )
    except TimeoutError as error:
        process.kill()
        await process.wait()
        raise OrcaCommandFailed("Timed out waiting for Orca.", "timeout") from error
    invalid = f"Invalid Orca response to {args[0]}. {stderr.decode(errors='replace')[:400]}"
    try:
        body = json.loads(stdout)
    except ValueError as error:
        raise OrcaCommandFailed(invalid, "invalid_json") from error
    if not isinstance(body, dict):
        raise OrcaCommandFailed(invalid, "invalid_json")
    returncode = process.returncode or 0
    return OrcaReply(returncode=returncode, ok=not returncode and bool(body.get("ok")), body=body)


async def call_orca(
    area: OrcaArea,
    *args: str,
    stdin: str | None = None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> dict[str, Any]:
    """Run one Orca command and return its result object.

    Raises:
        OrcaCommandFailed: On any failure, including a reply that is not ok or has no result.
    """
    reply = await run_orca(area, *args, stdin=stdin, timeout=timeout)
    if not reply.ok:
        raise OrcaCommandFailed(f"Orca {args[0]} failed: {str(reply.body)[:1500]}", "not_ok")
    result = reply.body.get("result") if reply.body is not None else None
    if not isinstance(result, dict):
        raise OrcaCommandFailed(
            f"Invalid Orca response to {args[0]}: no result object.", "no_result"
        )
    return result
