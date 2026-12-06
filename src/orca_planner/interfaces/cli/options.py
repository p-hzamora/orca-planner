from typing import Annotated

import typer

from orca_planner.interfaces.cli.errors import ConfirmationRequired


def require_confirmation(value: bool) -> bool:
    if not value:
        raise ConfirmationRequired("This command writes saved data.")
    return value


JsonOption = Annotated[bool, typer.Option("--json", help="Emit one JSON envelope.")]
YesOption = Annotated[
    bool,
    typer.Option(
        "--yes",
        "-y",
        callback=require_confirmation,
        help="Confirm the write. Every command that changes saved data needs it.",
    ),
]
