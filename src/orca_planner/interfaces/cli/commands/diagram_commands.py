import asyncio
from pathlib import Path
from typing import Annotated, cast

import typer

from orca_planner.bounded_context.planning.application.dtos.harness_dto import HarnessDto
from orca_planner.bounded_context.planning.application.handlers.commands.workflow_handler import (
    CompileHarness,
    ResolveDecision,
)
from orca_planner.bounded_context.planning.application.handlers.queries.decision_brief_handler import (
    DecisionBrief,
)
from orca_planner.bounded_context.planning.application.handlers.queries.parse_harness_handler import (
    ParseHarness,
)
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.commands.task_commands import describe
from orca_planner.interfaces.cli.documents import document
from orca_planner.interfaces.cli.options import JsonOption, YesOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.brief_response import DecisionBriefResponse
from orca_planner.interfaces.cli.responses.diagram_response import ValidationResponse
from orca_planner.interfaces.cli.responses.task_response import TaskResponse

diagram_app = typer.Typer(no_args_is_help=True)
decision_app = typer.Typer(no_args_is_help=True)


def _nodes(harness: HarnessDto, kind: str) -> tuple[str, ...]:
    return tuple(key for key, node in harness.nodes.items() if node.kind == kind)


def _parse(ctx: typer.Context, file: Path) -> HarnessDto:
    return cast(CliState, ctx.obj).build().harness.handle(ParseHarness(document(file)))


@diagram_app.command()
def validate(
    ctx: typer.Context,
    file: Annotated[Path, typer.Argument(help="YAML harness with a Mermaid diagram.")],
    machine: JsonOption = False,
) -> None:
    """Report every structural error in a harness without touching the store."""
    harness = _parse(ctx, file)
    emit(
        ValidationResponse(
            valid=True,
            steps=_nodes(harness, "task"),
            decisions=_nodes(harness, "decision"),
            approvals=_nodes(harness, "approval"),
        ),
        lambda r: (
            f"Valid: {len(r.steps)} steps, {len(r.decisions)} decisions, "
            f"{len(r.approvals)} approvals"
        ),
    )


@diagram_app.command()
def compile(
    ctx: typer.Context,
    task_id: str,
    file: Path,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Create the task's steps, prerequisites and decisions from a harness, then seal it."""
    harness = _parse(ctx, file)
    handlers = cast(CliState, ctx.obj).build()
    result = asyncio.run(handlers.workflow.handle(task_id, CompileHarness(harness=harness)))
    emit(TaskResponse.model_validate(result), describe)


@decision_app.command()
def resolve(
    ctx: typer.Context,
    task_id: str,
    node: str,
    branch: str,
    reason: Annotated[
        str | None,
        typer.Option(help="Why this branch; required when an agent makes the decision."),
    ] = None,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Record a decision's branch, or 'approved' for an approval node."""
    handlers = cast(CliState, ctx.obj).build()
    command = ResolveDecision(key=node, branch=branch, reason=reason)
    result = asyncio.run(handlers.workflow.handle(task_id, command))
    emit(TaskResponse.model_validate(result), describe)


@decision_app.command()
def brief(ctx: typer.Context, task_id: str, node: str, machine: JsonOption = False) -> None:
    """The brief is the full message an executor receives, not a summary: the step's
    instructions plus the task's request, inputs, parameters and checks.

    Export it for a decision node: the branches and where they lead, the step prompt, the
    request and upstream outputs.
    """
    query = DecisionBrief(task_id=task_id, node=node)
    dto = asyncio.run(cast(CliState, ctx.obj).build().decision_brief.handle(query))
    emit(DecisionBriefResponse.model_validate(dto), lambda r: r.content)
