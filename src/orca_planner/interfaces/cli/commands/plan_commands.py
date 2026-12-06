import asyncio
from pathlib import Path
from typing import Annotated, cast

import typer

from orca_planner.bounded_context.planning.application.handlers.commands.cover_case_handler import (
    CoverCase,
)
from orca_planner.bounded_context.planning.application.handlers.commands.create_plan_handler import (
    CreatePlan,
)
from orca_planner.bounded_context.planning.application.handlers.commands.specify_plan_handler import (
    SpecifyPlan,
)
from orca_planner.bounded_context.planning.application.handlers.queries.show_plan_handler import (
    ShowPlan,
)
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.errors import UnreadableDocument
from orca_planner.interfaces.cli.options import JsonOption, YesOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.plan_response import PlanResponse

plan_app = typer.Typer(no_args_is_help=True)


def document(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeError) as error:
        raise UnreadableDocument(f"Cannot read {path}.") from error


def describe(plan: PlanResponse) -> str:
    lines = [
        f"Plan {plan.id} ({plan.outcome})",
        f"Next step: {plan.next_step}",
        "",
        "Request",
        plan.request,
    ]
    if plan.specification is not None:
        lines.extend(["", "Specification", plan.specification])
    if plan.cases:
        lines.extend(["", "Requested tests"])
    for number, case in enumerate(plan.cases, 1):
        lines.extend([f"{number}. {case.request}", case.design or "(needs design)"])
    if plan.tasks:
        lines.append("Ready tasks: " + (", ".join(plan.ready) or "none"))
        for key, task in plan.tasks.items():
            lines.append(f"{key}: {task.definition.objective} (waiting on {list(task.blockers)})")
    return "\n".join(lines)


@plan_app.command()
def create(
    ctx: typer.Context,
    plan_id: str,
    request_file: Path,
    yes: YesOption = False,
    machine: JsonOption = False,
    request_test: Annotated[
        list[str] | None, typer.Option(help="Repeat per requested case.")
    ] = None,
) -> None:
    """Capture a request and its optional test cases."""
    command = CreatePlan(plan_id, document(request_file), tuple(request_test or []))
    dto = asyncio.run(cast(CliState, ctx.obj).build().create.handle(command))
    emit(PlanResponse.model_validate(dto), describe)


@plan_app.command()
def specify(
    ctx: typer.Context,
    plan_id: str,
    spec_file: Path,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Save the specification for subsequent work."""
    command = SpecifyPlan(plan_id, document(spec_file))
    dto = asyncio.run(cast(CliState, ctx.obj).build().specify.handle(command))
    emit(PlanResponse.model_validate(dto), describe)


@plan_app.command()
def cover(
    ctx: typer.Context,
    plan_id: str,
    case_number: int,
    design_file: Path,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Save the design for one numbered test case."""
    command = CoverCase(plan_id, case_number, document(design_file))
    dto = asyncio.run(cast(CliState, ctx.obj).build().cover.handle(command))
    emit(PlanResponse.model_validate(dto), describe)


@plan_app.command()
def show(ctx: typer.Context, plan_id: str, machine: JsonOption = False) -> None:
    """Show the saved request, designs, and next required step."""
    dto = asyncio.run(cast(CliState, ctx.obj).build().show.handle(ShowPlan(plan_id)))
    emit(PlanResponse.model_validate(dto), describe)
