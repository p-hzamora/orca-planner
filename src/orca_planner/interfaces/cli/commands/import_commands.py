import asyncio
from pathlib import Path
from typing import Annotated, Final, cast

import typer

from orca_planner.bounded_context.workflow.application.handlers.image_import_handlers import (
    ImageImportService,
    ImportReadResult,
    ImportWorkflowDiagram,
    ImportWorkflowImage,
)
from orca_planner.interfaces.cli.bootstrap import CliState, ReaderOptions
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
    ReadStatusResponse,
    describe_image_import,
    describe_read_status,
    to_image_import_response,
    to_read_status_response,
)

MAX_IMAGE_BYTES: Final = 5 * 1024 * 1024
DEFAULT_TIMEOUT_SECONDS: Final = 300.0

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
    model: Annotated[
        str | None,
        typer.Option("--model", help="Model of the Orca worker that reads the image."),
    ] = None,
    placement: Annotated[
        str | None,
        typer.Option(
            "--placement",
            help="Where the reading worker runs: child, current (default) or top-level.",
        ),
    ] = None,
    timeout: Annotated[
        float | None,
        typer.Option(
            "--timeout",
            min=1,
            help="Seconds to wait for the worker (default 300). Not with --no-wait.",
        ),
    ] = None,
    no_wait: Annotated[
        bool,
        typer.Option(
            "--no-wait", help="Start the read and print its handle; collect it with --result."
        ),
    ] = False,
    result: Annotated[
        str | None,
        typer.Option("--result", help="Handle of a read started with --no-wait."),
    ] = None,
    yes: SaveYesOption = False,
    machine: JsonOption = False,
) -> None:
    """Import a workflow from an image (or a flowchart text) as a draft with placeholder steps.

    A parseable SVG is read without a model. Any other image is read by an Orca worker: it goes
    to the worker's Claude session (your subscription), not the API, unless the API reader is
    configured with [vision] reader = "api". The image is never stored.
    """
    _check_usage(
        path=path,
        diagram=diagram,
        workflow_id=workflow_id,
        name=name,
        dry_run=dry_run,
        yes=yes,
        model=model,
        placement=placement,
        timeout=timeout,
        no_wait=no_wait,
        result=result,
    )
    options = ReaderOptions(model=model, placement=placement, force_worker=result is not None)
    state = cast(CliState, ctx.obj)
    if result is not None:
        emit(
            asyncio.run(_read_result(state.build_image_import(options), result)),
            describe_read_status,
        )
        return
    if not dry_run and not yes:
        raise ConfirmationRequired("This command writes saved data.")
    source = cast(Path, path if path is not None else diagram)
    label = name if name is not None else source.name
    if path is None:
        service = state.build_image_import(options)
        outcome = service.import_diagram(
            ImportWorkflowDiagram(label, document(source), workflow_id, dry_run)
        )
        emit(to_image_import_response(outcome), describe_image_import)
        return
    data = _read_image(path)
    if len(data) > MAX_IMAGE_BYTES:
        raise ImageTooLarge(label, len(data), MAX_IMAGE_BYTES)
    command = ImportWorkflowImage(
        label,
        data,
        workflow_id,
        dry_run,
        timeout_seconds=timeout if timeout is not None else DEFAULT_TIMEOUT_SECONDS,
    )
    service = state.build_image_import(options)
    if no_wait:
        emit(asyncio.run(_start(service, command)), describe_read_status)
        return
    emit(
        to_image_import_response(asyncio.run(service.import_image(command))), describe_image_import
    )


async def _start(service: ImageImportService, command: ImportWorkflowImage) -> ReadStatusResponse:
    return to_read_status_response(await service.start_image_read(command))


async def _read_result(service: ImageImportService, handle: str) -> ReadStatusResponse:
    return to_read_status_response(await service.read_status(ImportReadResult(handle)))


def _check_usage(
    *,
    path: Path | None,
    diagram: Path | None,
    workflow_id: str | None,
    name: str | None,
    dry_run: bool,
    yes: bool,
    model: str | None,
    placement: str | None,
    timeout: float | None,
    no_wait: bool,
    result: str | None,
) -> None:
    """Refuse option combinations that make no sense, before anything is read or built."""
    if result is not None:
        given = {
            "--path": path is not None,
            "--diagram": diagram is not None,
            "--no-wait": no_wait,
            "--model": model is not None,
            "--placement": placement is not None,
            "--timeout": timeout is not None,
            "--id": workflow_id is not None,
            "--name": name is not None,
            "--dry-run": dry_run,
            "--yes": yes,
        }
        if clashing := [flag for flag, present in given.items() if present]:
            raise InvalidUsage(f"--result cannot be combined with {', '.join(clashing)}.")
        return
    if (path is None) == (diagram is None):
        raise InvalidUsage("Pass exactly one of --path, --diagram and --result.")
    if diagram is not None:
        for flag, present in (
            ("--placement", placement is not None),
            ("--model", model is not None),
            ("--timeout", timeout is not None),
            ("--no-wait", no_wait),
        ):
            if present:
                raise InvalidUsage(f"{flag} applies to --path, not --diagram.")
    if no_wait and timeout is not None:
        raise InvalidUsage("--timeout cannot be combined with --no-wait.")
