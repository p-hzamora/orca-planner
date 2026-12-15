import asyncio
from typing import Annotated, cast

import typer

from orca_planner.bounded_context.planning.application.dtos.workspace_receipt_dto import (
    SubjectKind,
)
from orca_planner.bounded_context.planning.application.handlers.commands.orca_dispatch_handler import (
    Reconcile,
    StartDispatch,
)
from orca_planner.bounded_context.planning.application.handlers.commands.orca_start_handler import (
    StartWorkspace,
)
from orca_planner.exceptions.base import PlannerError
from orca_planner.exceptions.planning_errors import (
    InvalidPlacement,
    MissingOrcaRepo,
    MissingWorkerModel,
    UnknownWorkerModel,
)
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.commands.plan_commands import describe
from orca_planner.interfaces.cli.errors import InvalidOrcaSetting, InvalidUsage
from orca_planner.interfaces.cli.options import AllowMissingOption, JsonOption, YesOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.plan_response import PlanResponse
from orca_planner.interfaces.cli.responses.workspace_response import (
    WorkspaceReceiptResponse,
    workspace_text,
)

orca_app = typer.Typer(no_args_is_help=True)


def execute(ctx: typer.Context, command: Reconcile) -> None:
    dto = asyncio.run(cast(CliState, ctx.obj).build().dispatch.handle(command))
    emit(PlanResponse.model_validate(dto), describe)


def _translated(error: PlannerError) -> PlannerError:
    """Surface a domain reason as the CLI's usage or settings error, keeping its code."""
    metadata = {**error.metadata, "domain_code": error.error_code}
    if isinstance(error, (MissingWorkerModel, UnknownWorkerModel)):
        return InvalidUsage(error.message, metadata, next_steps=error.next_steps)
    if isinstance(error, MissingOrcaRepo):
        return InvalidUsage(error.message, metadata)
    return InvalidOrcaSetting(error.message, metadata)


@orca_app.command()
def dispatch(
    ctx: typer.Context,
    plan_id: str,
    task_id: str,
    assignment: str,
    run: Annotated[str, typer.Option(help="Orca Run ID (orca orchestration run-create).")],
    repo: Annotated[
        str | None,
        typer.Option(
            help="Orca repo selector for the new worktree, such as id:<repo-id>. "
            "Needed only for top-level. "
            "Defaults to repo under the orca table in .orca-planner/config.toml."
        ),
    ] = None,
    model: Annotated[
        str | None,
        typer.Option(
            help="Model the worker runs on, such as claude-sonnet-5-5; orca-planner derives "
            "the Orca agent from it (claude-* -> claude, gpt-*/codex-* -> codex). Defaults to "
            "the workflow node's worker model, then the step's, then model under the orca "
            "table in .orca-planner/config.toml."
        ),
    ] = None,
    effort: Annotated[
        str | None,
        typer.Option(
            help="Effort level passed to the worker with its model. Defaults to the task's "
            "worker effort, then effort under the orca table."
        ),
    ] = None,
    base: Annotated[
        str | None,
        typer.Option(
            help="Branch or ref the new worktree starts from. Defaults to base under the orca table."
        ),
    ] = None,
    placement: Annotated[
        str | None,
        typer.Option(
            help="Where the worker's worktree goes: child (default, inside the coordinator's "
            "workspace), current, or top-level (needs --repo). Defaults to placement under the "
            "orca table in .orca-planner/config.toml."
        ),
    ] = None,
    allow_missing: AllowMissingOption = False,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Reserve a ready task and launch one worker in an Orca worktree."""
    command = StartDispatch(
        plan_id=plan_id,
        key=task_id,
        assignment=assignment,
        run=run,
        repo=repo,
        model=model,
        base=base,
        effort=effort,
        placement=placement,
        allow_missing=allow_missing,
    )
    try:
        execute(ctx, command)
    except (MissingWorkerModel, UnknownWorkerModel, MissingOrcaRepo, InvalidPlacement) as error:
        raise _translated(error) from error


@orca_app.command()
def start(
    ctx: typer.Context,
    plan_id: Annotated[str | None, typer.Argument(help="Plan ID. Give this or --program.")] = None,
    program: Annotated[
        str | None,
        typer.Option(
            "--program",
            help="Program ID: one workspace named program-<id> drives every plan of the program.",
        ),
    ] = None,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Open one Orca workspace for a plan or program and launch its coordinator agent. Running
    it again returns the same receipt and launches nothing."""
    if (plan_id is None) == (program is None):
        raise InvalidUsage("Give exactly one of PLAN_ID or --program PROGRAM_ID.")
    kind: SubjectKind = "plan" if plan_id is not None else "program"
    subject = plan_id if plan_id is not None else cast(str, program)
    state = cast(CliState, ctx.obj)
    handlers = state.build()
    location = state.location()
    command = StartWorkspace(
        kind=kind,
        subject=subject,
        store=str(location.store),
        project=str(location.project),
        backend=location.backend,
    )
    try:
        dto = asyncio.run(handlers.start.handle(command))
    except (MissingWorkerModel, UnknownWorkerModel, MissingOrcaRepo) as error:
        raise _translated(error) from error
    emit(WorkspaceReceiptResponse.model_validate(dto), workspace_text)


@orca_app.command()
def reconcile(
    ctx: typer.Context,
    plan_id: str,
    task_id: str,
    assignment: str,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Recover a missing launch receipt without starting another worker."""
    execute(ctx, Reconcile(plan_id=plan_id, key=task_id, assignment=assignment))
