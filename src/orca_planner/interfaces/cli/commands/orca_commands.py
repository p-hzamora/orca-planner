import asyncio
from typing import Annotated, cast

import typer

from orca_planner.bounded_context.planning.application.handlers.commands.orca_dispatch_handler import (
    Reconcile,
    StartDispatch,
)
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.commands.plan_commands import describe
from orca_planner.interfaces.cli.options import JsonOption, YesOption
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
        str, typer.Option(help="Orca repo selector for the new worktree, such as id:<repo-id>.")
    ],
    agent: Annotated[str, typer.Option(help="Orca agent ID for the worker, such as claude.")],
    base: Annotated[
        str | None, typer.Option(help="Branch or ref the new worktree starts from.")
    ] = None,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Reserve a ready task and launch one worker in a new Orca worktree."""
    execute(
        ctx,
        StartDispatch(
            plan_id=plan_id,
            key=task_id,
            assignment=assignment,
            run=run,
            repo=repo,
            agent=agent,
            base=base,
        ),
    )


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
