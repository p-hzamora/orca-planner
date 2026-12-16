import os
import sys
import traceback
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path
from typing import Annotated

import typer

from orca_planner.exceptions.base import PlannerError
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.commands.diagram_commands import decision_app, diagram_app
from orca_planner.interfaces.cli.commands.import_commands import import_image
from orca_planner.interfaces.cli.commands.instructions_commands import instructions
from orca_planner.interfaces.cli.commands.orca_commands import orca_app
from orca_planner.interfaces.cli.commands.plan_commands import plan_app
from orca_planner.interfaces.cli.commands.skills_commands import skills_app
from orca_planner.interfaces.cli.commands.step_commands import step_app
from orca_planner.interfaces.cli.commands.step_definition_commands import step_definition_app
from orca_planner.interfaces.cli.commands.task_commands import task_app
from orca_planner.interfaces.cli.commands.workflow_commands import workflow_app
from orca_planner.interfaces.cli.errors import InvalidUsage, UnexpectedFailure
from orca_planner.interfaces.cli.exit_codes import ExitCode, exit_code_for
from orca_planner.interfaces.cli.legacy_names import check_legacy
from orca_planner.interfaces.cli.options import JsonOption
from orca_planner.interfaces.cli.output import emit, emit_error, output_scope
from orca_planner.interfaces.cli.responses.guide_response import VersionResponse

app = typer.Typer(
    help="Plan work as linked tasks and steps, and run it with agents.",
    epilog="Use --json for automation. Exit codes: 0 success, 1 failure, 2 usage, 130 interrupted.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
    context_settings={"help_option_names": ["-h", "--help"]},
)
WORKFLOWS = "Workflows: write, store and share reusable step definitions and workflows"
PLANS = "Plans: turn a request into tasks and drive them to the end"
AGENTS = "Agents"

app.add_typer(
    step_definition_app,
    name="step-definition",
    help="Create, edit, delete and inspect reusable step definitions.",
    rich_help_panel=WORKFLOWS,
)
app.add_typer(
    workflow_app,
    name="workflow",
    help="Create, edit, delete, promote and share reusable workflows.",
    rich_help_panel=WORKFLOWS,
)
app.command("import", rich_help_panel=WORKFLOWS)(import_image)
app.add_typer(
    plan_app,
    name="plan",
    help="Create, compile, bind and inspect plans of linked tasks.",
    rich_help_panel=PLANS,
)
app.command(rich_help_panel=PLANS)(instructions)
app.add_typer(
    task_app,
    name="task",
    help="Create, inspect, seal and delete tasks.",
    rich_help_panel=PLANS,
)
app.add_typer(
    step_app,
    name="step",
    help="Claim, brief, complete and retry the steps of a task.",
    rich_help_panel=PLANS,
)
app.add_typer(
    decision_app, name="decision", help="Resolve decisions and approvals.", rich_help_panel=PLANS
)
app.add_typer(
    diagram_app,
    name="diagram",
    help="Validate and compile a one-off decision diagram into a task.",
    rich_help_panel=PLANS,
)
app.add_typer(orca_app, name="orca", help="Run steps as Orca workers.", rich_help_panel=PLANS)
app.add_typer(
    skills_app,
    name="skills",
    help="Install the agent skill stub and read the version-matched guides it loads.",
    rich_help_panel=AGENTS,
)


def print_version(value: bool) -> None:
    if value:
        emit(
            VersionResponse(version=version("orca-planner")), lambda r: f"orca-planner {r.version}"
        )
        raise typer.Exit()


@app.callback()
def root(
    ctx: typer.Context,
    store: Annotated[
        Path | None, typer.Option(help="Plan store: a directory (file) or database (sqlite).")
    ] = None,
    backend: Annotated[
        str | None,
        typer.Option(help="Storage backend: file (default) or sqlite."),
    ] = None,
    env_file: Annotated[
        Path | None,
        typer.Option(envvar="ORCA_PLANNER_ENV_FILE", help="Settings file for this invocation."),
    ] = None,
    project: Annotated[
        Path | None,
        typer.Option(
            envvar="ORCA_PLANNER_PROJECT",
            help="Project root holding .orca-planner/config.toml and the project workflow layer. "
            "Defaults to the current directory.",
        ),
    ] = None,
    machine: JsonOption = False,
    show_version: Annotated[
        bool,
        typer.Option(
            "--version", callback=print_version, is_eager=True, help="Show the installed version."
        ),
    ] = False,
) -> None:
    ctx.obj = CliState(store=store, env_file=env_file, backend=backend, project=project)


def _machine_output(argv: Sequence[str]) -> bool:
    # Parse just the output preference, including for errors raised before a callback runs.
    arguments = iter(argv)
    for arg in arguments:
        if arg == "--":
            break
        if arg in {"--store", "--env-file", "--backend", "--project", "--workflow", "--param"}:
            next(arguments, None)
        elif arg == "--json":
            return True
    return False


def _unexpected() -> None:
    log = (
        Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state")
        / "orca-planner/errors.log"
    )
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8") as file:
            traceback.print_exc(file=file)
        message = f"Unexpected failure. See {log}."
    except OSError:
        traceback.print_exc(file=sys.stderr)
        message = "Unexpected failure. See stderr for details."
    emit_error(UnexpectedFailure(message))


def _usage_error(error: typer.TyperException) -> InvalidUsage:
    """Turn a click usage error into InvalidUsage.

    A "no such option" for `--agent` raised by `orca-planner orca dispatch` becomes the
    `--model` usage error. Detection is structural, so no private click module is imported.
    """
    context = getattr(error, "ctx", None)
    if (
        getattr(error, "option_name", None) == "--agent"
        and getattr(context, "command_path", "") == "orca-planner orca dispatch"
    ):
        sentence = "--model MODEL (such as claude-sonnet-5-5); orca-planner derives the agent."
        return InvalidUsage(
            f"--agent was replaced by --model: pass {sentence}", next_steps=(f"Pass {sentence}",)
        )
    return InvalidUsage(error.format_message())


def run(argv: Sequence[str]) -> int:
    with output_scope(_machine_output(argv)):
        try:
            check_legacy(argv)
            result = app(args=list(argv), prog_name="orca-planner", standalone_mode=False)
            return result if isinstance(result, int) else ExitCode.OK
        except PlannerError as error:
            emit_error(error)
            return exit_code_for(error)
        except typer.TyperException as error:
            emit_error(_usage_error(error))
            return ExitCode.USAGE
        except KeyboardInterrupt:
            return ExitCode.INTERRUPTED
        except typer.Abort as error:
            return (
                ExitCode.INTERRUPTED
                if isinstance(error.__cause__, KeyboardInterrupt)
                else ExitCode.FAILURE
            )
        except BrokenPipeError:
            return ExitCode.FAILURE
        except Exception:
            _unexpected()
            return ExitCode.FAILURE


def main() -> None:
    sys.exit(run(sys.argv[1:]))
