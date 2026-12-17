import asyncio
from typing import Annotated, cast

import typer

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
from orca_planner.interfaces.cli.commands.task_commands import describe
from orca_planner.interfaces.cli.errors import InvalidOrcaSetting, InvalidUsage
from orca_planner.interfaces.cli.options import AllowMissingOption, JsonOption, YesOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.task_response import TaskResponse
from orca_planner.interfaces.cli.responses.workspace_response import (
    WorkspaceReceiptResponse,
    workspace_text,
)

orca_app = typer.Typer(no_args_is_help=True)


def execute(ctx: typer.Context, command: Reconcile) -> None:
    dto = asyncio.run(cast(CliState, ctx.obj).build().dispatch.handle(command))
    emit(TaskResponse.model_validate(dto), describe)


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
    task_id: str,
    step_id: str,
    assignment: str,
    run: Annotated[str, typer.Option(help="Orca Run ID (orca orchestration run-create).")],
    repo: Annotated[
        str | None,
        typer.Option(
            help="Orca repo selector for the new worktree, such as id:<repo-id>. "
            "Needed for top-level. A child in another repo than the coordinator still nests "
            "under the coordinator's workspace. "
            "Defaults to repo under the orca table in .orca-planner/config.toml."
        ),
    ] = None,
    model: Annotated[
        str | None,
        typer.Option(
            help="Model the worker runs on, such as claude-sonnet-5-5; orca-planner derives "
            "the Orca agent from it (claude-* -> claude, gpt-*/codex-* -> codex). Defaults to "
            "the workflow node's worker model, then the step definition's, then model under the orca "
            "table in .orca-planner/config.toml."
        ),
    ] = None,
    effort: Annotated[
        str | None,
        typer.Option(
            help="Effort level passed to the worker with its model. Defaults to the step's "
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
    """Reserve a ready step and launch one worker in an Orca worktree."""
    command = StartDispatch(
        task_id=task_id,
        step_id=step_id,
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
    plan_id: Annotated[str, typer.Argument(help="Plan ID: one workspace named plan-<id>.")],
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Open one Orca workspace for a plan and launch its coordinator agent. The coordinator
    drives every task of the plan. Running it again returns the same receipt and launches
    nothing."""
    state = cast(CliState, ctx.obj)
    handlers = state.build()
    location = state.location()
    command = StartWorkspace(
        plan_id=plan_id,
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
    task_id: str,
    step_id: str,
    assignment: str,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Recover a missing launch receipt without starting another worker."""
    execute(ctx, Reconcile(task_id=task_id, step_id=step_id, assignment=assignment))
