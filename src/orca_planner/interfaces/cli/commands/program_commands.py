import asyncio
from pathlib import Path
from typing import cast

import typer

from orca_planner.bounded_context.planning.application.handlers.commands.compile_program_handler import (
    CompileProgram,
)
from orca_planner.bounded_context.planning.application.handlers.queries.show_program_handler import (
    ShowProgram,
)
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.commands.plan_commands import document
from orca_planner.interfaces.cli.options import JsonOption, YesOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.program_response import ProgramResponse

program_app = typer.Typer(no_args_is_help=True)


def describe(program: ProgramResponse) -> str:
    policy = "human in the loop" if program.hitl else "no human in the loop"
    lines = [
        f"Program {program.id} ({program.outcome})",
        f"{len(program.order)} plans, {policy}; done: {'yes' if program.done else 'no'}",
        "",
        "Order: " + ", ".join(program.order),
    ]
    lines += [f"{k.producer} -> {k.consumer}: {k.output}" for k in program.links]
    lines += ["", "Ready tasks: " + (", ".join(program.ready) or "none")]
    for plan_id, plan in program.plans.items():
        state = "finished" if plan.finished else plan.next_step
        lines += ["", f"{plan_id} [{plan.workflow}] ({state})"]
        for key, task in plan.tasks.items():
            waiting = f", waiting on {list(task.blockers)}" if task.blockers else ""
            lines.append(f"  {key}: {task.status}{waiting}")
    return "\n".join(lines)


@program_app.command()
def compile(
    ctx: typer.Context,
    file: Path,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Validate a program file, create every plan in it and record the links."""
    command = CompileProgram(text=document(file), base=file.parent)
    dto = asyncio.run(cast(CliState, ctx.obj).build().compile_program.handle(command))
    emit(ProgramResponse.from_dto(dto), describe)


@program_app.command()
def show(ctx: typer.Context, program_id: str, machine: JsonOption = False) -> None:
    """Show the program: order, links, readiness across plans and every plan's tasks."""
    dto = asyncio.run(
        cast(CliState, ctx.obj).build().show_program.handle(ShowProgram(program_id=program_id))
    )
    emit(ProgramResponse.from_dto(dto), describe)
