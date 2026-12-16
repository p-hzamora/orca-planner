"""Reading documents and NAME=VALUE options shared by the command modules."""

from pathlib import Path

from orca_planner.interfaces.cli.errors import InvalidUsage, UnreadableDocument


def document(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeError) as error:
        raise UnreadableDocument(f"Cannot read {path}.") from error


def pairs(values: list[str] | None, label: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for value in values or []:
        key, sep, rest = value.partition("=")
        if not sep or not key:
            raise InvalidUsage(f"{label} {value!r} must look like NAME=VALUE.")
        found[key] = rest
    return found
