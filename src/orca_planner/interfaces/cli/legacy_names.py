"""Old command names, refused with the name that replaced them.

The rename of plan, task and step moved every command to a new group. The old spellings do
not work; `check_legacy` turns each one into a `RenamedName` error (exit 2) that names the
replacement. Spellings that kept their name and changed meaning (`plan show`, `plan create`,
`instructions PLAN_ID`, `step brief` with two arguments) cannot be told apart and are not here.
"""

from collections.abc import Mapping, Sequence
from typing import Final

from orca_planner.interfaces.cli.errors import InvalidUsage


class RenamedName(InvalidUsage):
    __error_code__ = "renamed_name"

    def __init__(self, old: str, new: str) -> None:
        topic = new.removesuffix(" --help")
        super().__init__(
            f"'orca-planner {old}' was renamed to 'orca-planner {new}'.",
            {"old": old, "new": new},
            next_steps=(f"Run 'orca-planner {topic} --help'.",),
        )


# (group, command | None) -> replacement. `None` matches any other command of the group.
LEGACY_COMMANDS: Final[Mapping[tuple[str, str | None], str]] = {
    ("program", "compile"): "plan compile",
    ("program", "show"): "plan show",
    ("program", "create"): "plan create",
    ("program", "bind"): "plan bind",
    ("program", "add"): "task create --plan PLAN_ID",
    ("program", None): "plan --help",
    ("plan", "list"): "task list",
    ("plan", "events"): "task events",
    ("plan", "delete"): "task delete",
    ("plan", "seal"): "task seal",
    ("task", "put"): "step put",
    ("task", "split"): "step split",
    ("task", "brief"): "step brief",
    ("task", "claim"): "step claim",
    ("task", "complete"): "step complete",
    ("task", "fail"): "step fail",
    ("task", "retry"): "step retry",
    **{
        ("step", command): f"step-definition {command}"
        for command in (
            "create",
            "edit",
            "delete",
            "prune",
            "latest",
            "show",
            "list",
            "validate",
        )
    },
}

DROPPED_OPTION: Final = "--program"
# (group, command) -> replacement for the dropped option. A root command has an empty command.
LEGACY_OPTIONS: Final[Mapping[tuple[str, str], str]] = {
    ("orca", "start"): "orca start PLAN_ID",
    ("instructions", ""): "instructions PLAN_ID",
}

# Global options that take a value: the value is not a command word.
_GLOBAL_VALUE_OPTIONS: Final = frozenset({"--store", "--env-file", "--backend", "--project"})
# Options of the old `step brief` (now `step-definition brief`) that take a value.
_BRIEF_VALUE_OPTIONS: Final = frozenset({"--request", "--input", "--param", "--prior"})


def _words(argv: Sequence[str]) -> tuple[list[str], list[str]]:
    """Positional tokens and option names, leaving out the values of options that take one."""
    positionals: list[str] = []
    options: list[str] = []
    tokens = iter(argv)
    for token in tokens:
        if token == "--":
            positionals.extend(tokens)
            break
        old_brief = positionals[:2] == ["step", "brief"]
        if (token in _GLOBAL_VALUE_OPTIONS and not positionals) or (
            token in _BRIEF_VALUE_OPTIONS and old_brief
        ):
            next(tokens, None)
        elif token.startswith("-"):
            options.append(token.partition("=")[0])
        else:
            positionals.append(token)
    return positionals, options


def check_legacy(argv: Sequence[str]) -> None:
    """Raise `RenamedName` when `argv` starts with a command name that was renamed.

    Raises:
        RenamedName: Naming the command that replaced the one typed.
    """
    positionals, options = _words(argv)
    if not positionals:
        return
    group = positionals[0]
    command = positionals[1] if len(positionals) > 1 else None
    if group == "step" and command == "brief" and len(positionals) == 3:
        raise RenamedName("step brief", "step-definition brief")
    replacement = LEGACY_COMMANDS.get((group, command)) or LEGACY_COMMANDS.get((group, None))
    if replacement is not None:
        raise RenamedName(f"{group} {command}" if command else group, replacement)
    if DROPPED_OPTION in options:
        key = (group, command or "") if group != "instructions" else (group, "")
        replacement = LEGACY_OPTIONS.get(key)
        if replacement is not None:
            raise RenamedName(f"{' '.join(key).strip()} {DROPPED_OPTION}", replacement)
