from pathlib import Path
from typing import Annotated, Final, cast

import typer

from orca_planner.bounded_context.workflow.application.dtos.image_import_dto import ImageImportDto
from orca_planner.bounded_context.workflow.application.handlers.image_import_handlers import (
    ImportWorkflowDiagram,
    ImportWorkflowImage,
)
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.commands.plan_commands import document
from orca_planner.interfaces.cli.errors import (
    ConfirmationRequired,
    ImageTooLarge,
    InvalidUsage,
    UnreadableImage,
)
from orca_planner.interfaces.cli.options import JsonOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.image_import_response import (
    describe_image_import,
    to_image_import_response,
)

MAX_IMAGE_BYTES: Final = 5 * 1024 * 1024

# A plain flag: the command checks it after the usage errors, and only when it would save.
SaveYesOption = Annotated[
    bool,
    typer.Option(
        "--yes", "-y", help="Save the workflow. Without it only --dry-run is allowed (exit 2)."
    ),
]


def _read_image(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError as error:
        raise UnreadableImage(str(path), "not_found") from error
    except PermissionError as error:
        raise UnreadableImage(str(path), "permission_denied") from error
    except (IsADirectoryError, NotADirectoryError) as error:
        raise UnreadableImage(str(path), "not_a_file") from error
    except OSError as error:
        raise UnreadableImage(str(path), "io_error") from error


def import_image(
    ctx: typer.Context,
    path: Annotated[
        Path | None,
        # readable=False: the command reports an unreadable file as unreadable_image itself.
        typer.Option(
            "--path",
            help="Image of a workflow diagram: PNG, JPEG, WEBP, GIF or SVG.",
            readable=False,
        ),
    ] = None,
    diagram: Annotated[
        Path | None,
        typer.Option(
            "--diagram",
            help="Mermaid flowchart, as printed by --dry-run, in place of an image.",
            readable=False,
        ),
    ] = None,
    workflow_id: Annotated[
        str | None, typer.Option("--id", help="Workflow id (default: slug of the name).")
    ] = None,
    name: Annotated[
        str | None,
        typer.Option(
            "--name", help="Original file name when --path or --diagram is a temporary copy."
        ),
    ] = None,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Print the extracted diagram; save nothing.")
    ] = False,
    yes: SaveYesOption = False,
    machine: JsonOption = False,
) -> None:
    """Import a workflow from an image (or a flowchart text) as a draft with placeholder steps.

    A parseable SVG is read without a model. Any other image goes to the vision model you
    configured with ORCA_PLANNER_VISION_PROVIDER and ANTHROPIC_API_KEY. The image never
    leaves the machine except to that provider, and is never stored.
    """
    if (path is None) == (diagram is None):
        raise InvalidUsage("Pass exactly one of --path and --diagram.")
    if not dry_run and not yes:
        raise ConfirmationRequired("This command writes saved data.")
    source = cast(Path, path if path is not None else diagram)
    label = name if name is not None else source.name
    service_input: ImportWorkflowImage | ImportWorkflowDiagram
    if path is not None:
        data = _read_image(path)
        if len(data) > MAX_IMAGE_BYTES:
            raise ImageTooLarge(label, len(data), MAX_IMAGE_BYTES)
        service_input = ImportWorkflowImage(label, data, workflow_id, dry_run)
    else:
        service_input = ImportWorkflowDiagram(label, document(source), workflow_id, dry_run)
    service = cast(CliState, ctx.obj).build_image_import()
    result: ImageImportDto = (
        service.import_image(service_input)
        if isinstance(service_input, ImportWorkflowImage)
        else service.import_diagram(service_input)
    )
    emit(to_image_import_response(result), describe_image_import)
