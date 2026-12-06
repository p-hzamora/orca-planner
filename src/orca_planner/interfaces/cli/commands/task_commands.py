import asyncio
from pathlib import Path
from typing import Annotated, cast

import typer
from pydantic import TypeAdapter, ValidationError

from orca_planner.bounded_context.planning.application.dtos.task_dto import (
    DefinitionDto,
    EvidenceDto,
)
from orca_planner.bounded_context.planning.application.handlers.commands.workflow_handler import (
    ClaimTask,
    CompleteTask,
    FailTask,
    PutTask,
    RetryTask,
    SealPlan,
    SplitTask,
    WorkflowCommand,
)
from orca_planner.bounded_context.planning.application.handlers.queries.task_brief_handler import (
    TaskBrief,
)
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.commands.plan_commands import describe, document, plan_app
from orca_planner.interfaces.cli.errors import InvalidUsage
from orca_planner.interfaces.cli.options import JsonOption, YesOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.brief_response import BriefResponse
from orca_planner.interfaces.cli.responses.plan_response import PlanResponse

task_app = typer.Typer(no_args_is_help=True)


def apply(ctx: typer.Context, plan_id: str, command: WorkflowCommand) -> None:
    result = asyncio.run(cast(CliState, ctx.obj).build().workflow.handle(plan_id, command))
    emit(PlanResponse.model_validate(result), describe)


@task_app.command()
def put(
    ctx: typer.Context,
    plan_id: str,
    file: Path,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Create or replace an unsealed task using a JSON definition."""
    try:
        definition = DefinitionDto.model_validate_json(document(file))
    except ValidationError as error:
        raise InvalidUsage(str(error)) from error
    apply(ctx, plan_id, PutTask(definition=definition))


@task_app.command()
def split(
    ctx: typer.Context,
    plan_id: str,
    task_id: str,
    file: Path,
    reason: Annotated[str, typer.Option(help="Why the task is split; kept with the plan.")],
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Split a pending task into child tasks from a JSON list of definitions.

    Children start after the task's own prerequisites and may require each other. Together
    they must produce every output and cover every done-when check of the task; siblings
    that may run at the same time must write different paths. The task completes when all
    of its children do.
    """
    try:
        children = TypeAdapter(tuple[DefinitionDto, ...]).validate_json(document(file))
    except ValidationError as error:
        raise InvalidUsage(str(error)) from error
    apply(ctx, plan_id, SplitTask(key=task_id, children=children, reason=reason))


@plan_app.command()
def seal(
    ctx: typer.Context, plan_id: str, yes: YesOption = False, machine: JsonOption = False
) -> None:
    """Check all dependencies and freeze the task graph."""
    apply(ctx, plan_id, SealPlan())


@task_app.command()
def brief(ctx: typer.Context, plan_id: str, task_id: str, machine: JsonOption = False) -> None:
    """Export a self-contained executor brief, including upstream results."""
    query = TaskBrief(plan_id=plan_id, task_id=task_id)
    dto = asyncio.run(cast(CliState, ctx.obj).build().brief.handle(query))
    emit(BriefResponse.model_validate(dto), lambda r: r.content)


@task_app.command()
def claim(
    ctx: typer.Context,
    plan_id: str,
    task_id: str,
    assignment: str,
    worker: Annotated[str, typer.Option(help="Executor identity.")],
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Atomically claim a ready task with a unique, retry-safe assignment ID."""
    apply(ctx, plan_id, ClaimTask(key=task_id, assignment=assignment, worker=worker))


@task_app.command()
def complete(
    ctx: typer.Context,
    plan_id: str,
    task_id: str,
    assignment: str,
    file: Path,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Settle an assignment with JSON output and verification evidence."""
    try:
        evidence = EvidenceDto.model_validate_json(document(file))
    except ValidationError as error:
        raise InvalidUsage(str(error)) from error
    apply(ctx, plan_id, CompleteTask(key=task_id, assignment=assignment, evidence=evidence))


@task_app.command()
def fail(
    ctx: typer.Context,
    plan_id: str,
    task_id: str,
    assignment: str,
    reason: str,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Record an unsuccessful attempt and keep dependents blocked."""
    apply(ctx, plan_id, FailTask(key=task_id, assignment=assignment, reason=reason))


@task_app.command()
def retry(
    ctx: typer.Context,
    plan_id: str,
    task_id: str,
    assignment: str,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Release a failed assignment for a fresh attempt."""
    apply(ctx, plan_id, RetryTask(key=task_id, assignment=assignment))
