"""The `skills` CLI (https://skills.sh), run through npx. It knows where each agent keeps skills."""

import json
import shutil
import subprocess
from pathlib import Path

from orca_planner.interfaces.cli.errors import NpxFailed, NpxMissing


def _run(args: tuple[str, ...], capture: bool) -> str:
    npx = shutil.which("npx")
    if npx is None:
        raise NpxMissing("npx was not found on PATH.")
    command = [npx, "--yes", "skills", *args]  # this --yes only lets npx download `skills`
    done = subprocess.run(command, capture_output=capture, text=True, check=False)
    if done.returncode != 0:
        raise NpxFailed(
            f"'npx skills {args[0]}' exited with {done.returncode}.",
            metadata={"output": f"{done.stdout or ''}{done.stderr or ''}".strip()},
        )
    return done.stdout or ""


def add(source: Path, machine: bool) -> None:
    """Interactive unless `machine`, which keeps stdout for the JSON envelope."""
    _run(("add", str(source), "--global", *(("--yes",) if machine else ())), capture=machine)


def remove(names: tuple[str, ...], machine: bool) -> None:
    _run(("remove", *names, "--global", *(("--yes",) if machine else ())), capture=machine)


def installed() -> dict[str, Path]:
    """Globally installed skill name to its folder."""
    output = _run(("list", "--global", "--json"), capture=True)
    try:
        return {s["name"]: Path(s["path"]) for s in json.loads(output) if s.get("path")}
    except (ValueError, KeyError, TypeError) as error:
        raise NpxFailed(
            "Could not read the output of 'npx skills list'.", metadata={"output": output}
        ) from error
