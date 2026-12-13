from typing import Annotated

import typer

from orca_planner.interfaces.cli.errors import ConfirmationRequired


def require_confirmation(value: bool) -> bool:
    if not value:
        raise ConfirmationRequired("This command writes saved data.")
    return value


JsonOption = Annotated[bool, typer.Option("--json", help="Emit one JSON envelope.")]
# `--yes` without a callback: the command itself reports a dry run and exits 2.
PreviewYesOption = Annotated[
    bool,
    typer.Option(
        "--yes",
        "-y",
        help="Delete for real. Without it the command lists what it would remove and exits 2.",
    ),
]
YesOption = Annotated[
    bool,
    typer.Option(
        "--yes",
        "-y",
        callback=require_confirmation,
        help="Confirm the write. Every command that changes saved data needs it.",
    ),
]
AllowMissingOption = Annotated[
    bool,
    typer.Option(
        "--allow-missing", help="Go ahead although required skills or agents are not installed."
    ),
]
