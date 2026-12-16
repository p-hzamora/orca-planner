import asyncio
import re
from pathlib import Path
from typing import Annotated, cast

import typer

from orca_planner.bounded_context.planning.application.handlers.commands.add_program_plan_handler import (
    AddProgramPlan,
)
from orca_planner.bounded_context.planning.application.handlers.commands.bind_program_handler import (
    BindProgram,
)
from orca_planner.bounded_context.planning.application.handlers.commands.compile_program_handler import (
    CompileProgram,
)
from orca_planner.bounded_context.planning.application.handlers.commands.create_program_handler import (
    CreateProgram,
)
from orca_planner.bounded_context.planning.application.handlers.queries.show_program_handler import (
    ShowProgram,
)
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.commands.plan_commands import document, pairs
from orca_planner.interfaces.cli.errors import InvalidUsage
from orca_planner.interfaces.cli.options import JsonOption, YesOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.program_response import ProgramResponse
from orca_planner.interfaces.cli.responses.workspace_response import (
    WorkspaceReceiptResponse,
    workspace_text,
)

program_app = typer.Typer(no_args_is_help=True)


def describe(program: ProgramResponse) -> str:
    policy = "human in the loop" if program.hitl else "no human in the loop"
    kind = "open" if program.open else "compiled"
    lines = [
        f"Program {program.id} ({program.outcome})",
        f"{len(program.order)} plans, {policy}, {kind}; done: {'yes' if program.done else 'no'}",
    ]
    if not program.order:
        return "\n".join(
            [
                *lines,
                "",
                f"No plans yet. Add one: orca-planner program add {program.id} PLAN_ID "
                "REQUEST_FILE --workflow NAME --yes",
            ]
        )
    lines += ["", "Order: " + ", ".join(program.order)]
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


@program_app.command()
def create(
    ctx: typer.Context,
    program_id: str,
    hitl: Annotated[
        bool,
        typer.Option(
            "--hitl/--no-hitl",
            help="Required: put a person in the loop for every plan of the program or not.",
        ),
    ],
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Create an empty program that plans are added to later with `program add`. Repeating it
    with the same setting returns `unchanged`; another setting is `program_exists`."""
    dto = asyncio.run(
        cast(CliState, ctx.obj).build().create_program.handle(CreateProgram(program_id, hitl))
    )
    emit(ProgramResponse.from_dto(dto), describe)


def takes(values: list[str] | None) -> tuple[tuple[str, str], ...]:
    found: list[tuple[str, str]] = []
    for value in values or []:
        producer, sep, output = value.partition(":")
        if not sep or not producer or not output:
            raise InvalidUsage(f"--takes {value!r} must look like FROM_PLAN:OUTPUT.")
        found.append((producer, output))
    return tuple(dict.fromkeys(found))


@program_app.command()
def add(
    ctx: typer.Context,
    program_id: str,
    plan_id: str,
    request_file: Path,
    workflow: Annotated[
        str | None,
        typer.Option(
            help="Build the plan from WORKFLOW or WORKFLOW@VERSION. Without it the plan is "
            "left for manual decomposition and cannot take outputs."
        ),
    ] = None,
    param: Annotated[
        list[str] | None, typer.Option(help="NAME=VALUE for a workflow parameter.")
    ] = None,
    takes_option: Annotated[
        list[str] | None,
        typer.Option(
            "--takes",
            help="FROM_PLAN:OUTPUT: the plan takes that output of a plan already in the "
            "program. Repeat for several.",
        ),
    ] = None,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Create a plan from a request file and add it to an open program, with the same checks
    as `program compile`. The plan follows the program's human-in-the-loop setting."""
    command = AddProgramPlan(
        program_id=program_id,
        plan_id=plan_id,
        request=document(request_file),
        workflow=workflow,
        params=pairs(param, "--param"),
        takes=takes(takes_option),
    )
    dto = asyncio.run(cast(CliState, ctx.obj).build().add_program_plan.handle(command))
    emit(ProgramResponse.from_dto(dto), describe)


_WINDOWS_PATH = re.compile(r"[A-Za-z]:[\\/]")
_BAD = "--workspace must be an Orca worktree ID, <repoId>::<absolute path>, or an absolute path."


def check_workspace(workspace: str) -> None:
    """Refuse a `--workspace` value that is not an Orca worktree ID, `<id>::<path>` or a path.

    Orca owns the `<id>::<path>` form, so its path is not checked on disk; a plain absolute
    path must be an existing directory. Spaces are fine inside a path, never at its ends.
    """
    if not workspace or workspace != workspace.strip() or re.search(r"[\t\r\n]", workspace):
        raise InvalidUsage(_BAD)
    identifier, sep, path = workspace.partition("::")
    if sep:
        absolute = path.startswith("/") or _WINDOWS_PATH.match(path) is not None
        if not identifier or re.search(r"[\s/:]", identifier) or not absolute:
            raise InvalidUsage(_BAD)
    elif workspace.startswith("/"):
        if not Path(workspace).is_dir():
            raise InvalidUsage(f"--workspace {workspace!r} is not an existing directory.")
    elif _WINDOWS_PATH.match(workspace) is None and (
        "/" in workspace or any(c.isspace() for c in workspace)
    ):
        raise InvalidUsage(_BAD)


@program_app.command()
def bind(
    ctx: typer.Context,
    program_id: str,
    workspace: Annotated[
        str,
        typer.Option(
            help="The Orca workspace that coordinates the program: its worktree ID (plain, or "
            "REPO_ID::ABSOLUTE_PATH as Orca prints it), or its absolute path."
        ),
    ],
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Record an Orca workspace as the program's coordinator workspace, the receipt `orca start
    --program` saves, so that command returns it and opens no second workspace. Repeating it
    for the same workspace returns the receipt; another workspace is `program_bound`, and a
    workspace that coordinates another program is `workspace_bound`."""
    check_workspace(workspace)
    state = cast(CliState, ctx.obj)
    location = state.location()
    command = BindProgram(
        program_id=program_id,
        workspace=workspace,
        store=str(location.store),
        project=str(location.project),
        backend=location.backend,
    )
    dto = asyncio.run(state.build().bind_program.handle(command))
    emit(WorkspaceReceiptResponse.model_validate(dto), workspace_text)
