"""Evidence given as options to 'task complete', keyed the way the task's brief shows it.

An output is named; a done-when check or GUI check is named by its number in the brief
(1, 2, ...) or by its exact text. Options are laid over the evidence file, if one is given.
"""

from collections.abc import Sequence

from orca_planner.interfaces.cli.errors import InvalidUsage
from orca_planner.interfaces.cli.responses.plan_response import DefinitionResponse


def _pairs(items: Sequence[str], option: str) -> list[tuple[str, str]]:
    pairs = []
    for item in items:
        key, sep, value = item.partition("=")
        if not sep or not key.strip():
            raise InvalidUsage(f"{option} takes KEY=VALUE, got {item!r}.")
        pairs.append((key.strip(), value))
    return pairs


def _named(pairs: list[tuple[str, str]], names: Sequence[str], option: str) -> dict[str, str]:
    if unknown := [key for key, _ in pairs if key not in names]:
        raise InvalidUsage(
            f"{option} names {unknown}; this task has {list(names)}.", {"known": list(names)}
        )
    return dict(pairs)


def _checks(pairs: list[tuple[str, str]], checks: Sequence[str], option: str) -> dict[str, str]:
    resolved = {}
    for key, value in pairs:
        if key.isdigit() and 1 <= int(key) <= len(checks):
            resolved[checks[int(key) - 1]] = value
        elif key in checks:
            resolved[key] = value
        else:
            numbered = [f"{n}. {check}" for n, check in enumerate(checks, 1)]
            raise InvalidUsage(
                f"{option} {key!r} is not a check of this task.", {"checks": numbered}
            )
    return resolved


def merge(
    base: dict[str, dict[str, str]],
    definition: DefinitionResponse,
    *,
    outputs: Sequence[str],
    checks: Sequence[str],
    gui: Sequence[str],
) -> dict[str, dict[str, str]]:
    """The evidence file's sections with every option laid over them."""
    return {
        "outputs": base.get("outputs", {})
        | _named(_pairs(outputs, "--output"), definition.outputs, "--output"),
        "criteria": base.get("criteria", {})
        | _checks(_pairs(checks, "--check"), definition.criteria, "--check"),
        "gui": base.get("gui", {}) | _checks(_pairs(gui, "--gui"), definition.gui_checks, "--gui"),
    }
