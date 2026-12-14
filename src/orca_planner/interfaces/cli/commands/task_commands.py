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
from orca_planner.bounded_context.planning.application.handlers.queries.show_plan_handler import (
    ShowPlan,
)
from orca_planner.bounded_context.planning.application.handlers.queries.task_brief_handler import (
    TaskBrief,
)
from orca_planner.interfaces.cli import evidence as evidence_options
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.commands.plan_commands import describe, document, plan_app
from orca_planner.interfaces.cli.errors import InvalidUsage
from orca_planner.interfaces.cli.options import AllowMissingOption, JsonOption, YesOption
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
    """The brief is the full message an executor receives, not a summary: the step's
    instructions plus the plan's request, inputs, parameters and checks.

    Export it for a task, including the results of upstream tasks.
    """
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
    allow_missing: AllowMissingOption = False,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Atomically claim a ready task with a unique, retry-safe assignment ID."""
    command = ClaimTask(
        key=task_id, assignment=assignment, worker=worker, allow_missing=allow_missing
    )
    apply(ctx, plan_id, command)


@task_app.command()
def complete(
    ctx: typer.Context,
    plan_id: str,
    task_id: str,
    assignment: str,
    file: Annotated[Path | None, typer.Argument(help="Evidence JSON; options add to it.")] = None,
    output: Annotated[
        list[str] | None,
        typer.Option("--output", help="NAME=VALUE for one declared output. Repeatable."),
    ] = None,
    check: Annotated[
        list[str] | None,
        typer.Option(
            "--check",
            help="N=NOTE for done-when check N as numbered in the brief, or TEXT=NOTE. Repeatable.",
        ),
    ] = None,
    gui: Annotated[
        list[str] | None,
        typer.Option("--gui", help="N=NOTE for GUI check N, or TEXT=NOTE. Repeatable."),
    ] = None,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Settle an assignment with its outputs and the evidence for each check.

    Give the evidence as a JSON file ({"outputs": {...}, "criteria": {...}}), as options, or
    both: options are laid over the file. With options, a check is named by its number in the
    brief's "Done when" list, so its text need not be copied. Every output and check must be
    covered; the error lists what is missing.
    """
    base: dict[str, dict[str, str]] = {}
    if file is not None:
        try:
            base = EvidenceDto.model_validate_json(document(file)).model_dump()
        except ValidationError as error:
            raise InvalidUsage(str(error)) from error
    elif not (output or check or gui):
        raise InvalidUsage("Give an evidence file or --output/--check options.")
    if output or check or gui:
        state = cast(CliState, ctx.obj).build()
        plan = PlanResponse.model_validate(asyncio.run(state.show.handle(ShowPlan(plan_id))))
        if task := plan.tasks.get(task_id):  # an unknown task is reported by the plan
            base = evidence_options.merge(
                base,
                task.definition,
                outputs=output or [],
                checks=check or [],
                gui=gui or [],
            )
    evidence = EvidenceDto.model_validate(base)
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
