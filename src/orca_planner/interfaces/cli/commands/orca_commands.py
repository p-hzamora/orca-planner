import asyncio
from typing import Annotated, cast

import typer

from orca_planner.bounded_context.planning.application.handlers.commands.orca_dispatch_handler import (
    Reconcile,
    StartDispatch,
)
from orca_planner.exceptions.planning_errors import MissingOrcaRepo, MissingWorkerAgent
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.commands.plan_commands import describe
from orca_planner.interfaces.cli.errors import InvalidUsage
from orca_planner.interfaces.cli.options import AllowMissingOption, JsonOption, YesOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.plan_response import PlanResponse

orca_app = typer.Typer(no_args_is_help=True)


def execute(ctx: typer.Context, command: Reconcile) -> None:
    dto = asyncio.run(cast(CliState, ctx.obj).build().dispatch.handle(command))
    emit(PlanResponse.model_validate(dto), describe)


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
            "Defaults to repo under the orca table in .orca-planner/config.toml."
        ),
    ] = None,
    agent: Annotated[
        str | None,
        typer.Option(
            help="Orca agent ID for the worker, such as claude. Defaults to the task's worker "
            "agent, then agent under the orca table in .orca-planner/config.toml."
        ),
    ] = None,
    effort: Annotated[
        str | None,
        typer.Option(
            help="Effort level passed to the worker. Defaults to the task's worker effort."
        ),
    ] = None,
    base: Annotated[
        str | None,
        typer.Option(
            help="Branch or ref the new worktree starts from. Defaults to base under the orca table."
        ),
    ] = None,
    allow_missing: AllowMissingOption = False,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Reserve a ready task and launch one worker in a new Orca worktree."""
    command = StartDispatch(
        plan_id=plan_id,
        key=task_id,
        assignment=assignment,
        run=run,
        repo=repo,
        agent=agent,
        base=base,
        effort=effort,
        allow_missing=allow_missing,
    )
    try:
        execute(ctx, command)
    except (MissingWorkerAgent, MissingOrcaRepo) as error:
        raise InvalidUsage(
            error.message, {**error.metadata, "domain_code": error.error_code}
        ) from error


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
