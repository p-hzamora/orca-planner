from pathlib import Path
from typing import Annotated

import typer

from orca_planner.bounded_context.library.application.handlers.workflow_handlers import (
    CreateWorkflow,
    EditWorkflow,
)
from orca_planner.interfaces.cli.bootstrap import build_workflows
from orca_planner.interfaces.cli.commands.plan_commands import document
from orca_planner.interfaces.cli.commands.step_commands import FromOption, UserOption, edit_text
from orca_planner.interfaces.cli.options import JsonOption, YesOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.workflow_response import (
    WorkflowEntryResponse,
    WorkflowListResponse,
)

workflow_app = typer.Typer(no_args_is_help=True)

SKELETON = """id: {workflow_id}
description: One line saying what this workflow delivers.
params: {{}}
diagram: |
  flowchart TD
    intake[Intake] --> specify[Specify]
nodes:
  intake: {{uses: intake@1}}
  specify: {{uses: specify@1}}
"""


def describe(entry: WorkflowEntryResponse) -> str:
    workflow = entry.workflow
    lines = [
        f"{workflow.id}@{workflow.version} [{workflow.status}] "
        f"({entry.outcome}, {entry.layer or 'file'})",
        workflow.description,
        f"Nodes: {len(workflow.nodes)}",
    ]
    if entry.versions:
        lines.append(f"Versions: {', '.join(map(str, entry.versions))}")
    if entry.needs_human:
        lines.append(f"Decisions a person settles (needs --hitl): {', '.join(entry.needs_human)}")
    if entry.missing_skills or entry.missing_agents:
        lines.append(
            f"Missing: skills {list(entry.missing_skills)}, agents {list(entry.missing_agents)}"
        )
    lines += [f"Warning: {w}" for w in entry.warnings]
    return "\n".join(lines)


def _emit(entry: object) -> None:
    emit(WorkflowEntryResponse.model_validate(entry), describe)


@workflow_app.command()
def create(
    workflow_id: str,
    source: FromOption = None,
    user: UserOption = False,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Add a new workflow to the project (or user) library as draft version 1."""
    text = edit_text(source, SKELETON.format(workflow_id=workflow_id))
    layer = "user" if user else "project"
    _emit(build_workflows().create(CreateWorkflow(text, layer, workflow_id)))


@workflow_app.command()
def edit(
    workflow_id: str,
    source: FromOption = None,
    user: UserOption = False,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Change a workflow. Tested or pinned versions are frozen: you get a new draft."""
    library = build_workflows()
    text = document(source) if source else edit_text(None, library.document(workflow_id))
    _emit(library.edit(EditWorkflow(workflow_id, text, "user" if user else "project")))


@workflow_app.command()
def show(
    ref: Annotated[str, typer.Argument(help="WORKFLOW_ID or WORKFLOW_ID@VERSION.")],
    mermaid: Annotated[
        bool, typer.Option("--mermaid", help="Print only the Mermaid diagram.")
    ] = False,
    machine: JsonOption = False,
) -> None:
    """Show a workflow, the steps it pins and what it needs to run."""
    entry = WorkflowEntryResponse.model_validate(build_workflows().show(ref))
    if mermaid and not machine:
        typer.echo(entry.mermaid, nl=False)
        return
    emit(entry, lambda r: describe(r) + "\n\n" + r.mermaid)


@workflow_app.command("list")
def list_workflows(machine: JsonOption = False) -> None:
    """List the latest version of every workflow across the libraries."""
    entries = build_workflows().list()
    emit(
        WorkflowListResponse(
            workflows=tuple(WorkflowEntryResponse.model_validate(e) for e in entries)
        ),
        lambda r: (
            "\n".join(
                f"{e.workflow.id}@{e.workflow.version}\t{e.layer}\t{e.workflow.status}\t"
                f"{e.workflow.description}"
                for e in r.workflows
            )
            or "No workflows."
        ),
    )


@workflow_app.command()
def validate(file: Path, machine: JsonOption = False) -> None:
    """Check a workflow file against the step library without saving it."""
    _emit(build_workflows().validate(document(file)))
