from pathlib import Path
from typing import Annotated

import click
import typer

from orca_planner.bounded_context.workflow.application.handlers.step_handlers import (
    CreateStep,
    DeleteStep,
    EditStep,
    PruneSteps,
    RenderBrief,
)
from orca_planner.interfaces.cli.bootstrap import build_steps
from orca_planner.interfaces.cli.documents import document
from orca_planner.interfaces.cli.errors import InvalidUsage
from orca_planner.interfaces.cli.options import JsonOption, YesOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.step_definition_response import (
    BriefTextResponse,
    DeletedResponse,
    LatestResponse,
    PrunedResponse,
    StepDefinitionEntryResponse,
    StepDefinitionListResponse,
    describe_deleted,
    describe_pruned,
)

step_definition_app = typer.Typer(no_args_is_help=True)

FromOption = Annotated[
    Path | None,
    typer.Option(
        "--from", help="Read the YAML document from this file instead of opening $EDITOR."
    ),
]
UserOption = Annotated[
    bool,
    typer.Option(
        "--user",
        help="Write to the user workflow store (~/.orca-planner), shared by every project.",
    ),
]

SKELETON = """id: {step_id}
kind: task
description: One line saying what this step achieves.
inputs: []
outputs: []
writes: []
reads_forbidden: []
requires:
  skills: []
  agents: []
  tools: []
# Use a skill, agent or tool only where the executor has it; say what to do otherwise.
optional: []
#  - skill: noesis
#    use: Run `noesis search` on the request's topic and read the prior decisions it returns.
#    otherwise: Search the repository and its docs for the context you need.
prompt: |
  Fixed instructions. Name the exact skills, agents and commands to use.
done_when:
  - an observable check
"""


def edit_text(source: Path | None, initial: str) -> str:
    if source is not None:
        return document(source)
    try:
        edited = click.edit(initial, extension=".yaml", require_save=True)
    except click.ClickException as error:
        raise InvalidUsage(f"The editor failed: {error.format_message()}") from error
    if edited is None:
        raise InvalidUsage("The editor closed without saving; nothing was changed.")
    return edited


def describe(entry: StepDefinitionEntryResponse) -> str:
    step = entry.step
    lines = [
        f"{step.id}@{step.version} [{step.kind}{f': {step.profile}' if step.profile else ''}] "
        f"({entry.outcome}, {entry.layer or 'file'})",
        step.description,
    ]
    if entry.versions:
        lines.append(f"Versions: {', '.join(map(str, entry.versions))}")
    if entry.pinned_by:
        lines.append(f"Pinned by: {', '.join(entry.pinned_by)}")
    if step.inputs or step.outputs:
        lines.append(f"Inputs: {list(step.inputs)} -> outputs: {list(step.outputs)}")
    if step.implements is not None:
        lines.append(f"Implements: role:{step.implements} variant {step.variant}")
    if step.worker is not None:
        parts = [
            f"{name} {value}"
            for name, value in (("model", step.worker.model), ("effort", step.worker.effort))
            if value is not None
        ]
        lines.append(f"Worker: {', '.join(parts)}" if parts else "Worker: none")
    if entry.gaps:
        lines.append(
            f"Warning: {step.id} is not ready to run yet: it needs {' and '.join(entry.gaps)}."
        )
    caps = entry.capabilities
    if not caps.checked:
        lines.append(f"Warning: {caps.note}")
    elif caps.missing_skills or caps.missing_agents:
        lines.append(
            f"Missing: skills {list(caps.missing_skills)}, agents {list(caps.missing_agents)}"
        )
    return "\n".join(lines)


def _pairs(values: list[str] | None, label: str) -> dict[str, str]:
    pairs: dict[str, str] = {}
    for value in values or []:
        key, sep, rest = value.partition("=")
        if not sep or not key:
            raise InvalidUsage(f"{label} {value!r} must look like NAME=VALUE.")
        pairs[key] = rest
    return pairs


@step_definition_app.command()
def create(
    step_id: str,
    source: FromOption = None,
    user: UserOption = False,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Add a new step definition to the project (or user) workflow store as version 1."""
    text = edit_text(source, SKELETON.format(step_id=step_id))
    entry = build_steps().create(CreateStep(text, "user" if user else "project", step_id))
    emit(StepDefinitionEntryResponse.model_validate(entry), describe)


@step_definition_app.command()
def edit(
    step_id: str,
    source: FromOption = None,
    user: UserOption = False,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Change a step definition. A version that something pins is never changed: you get a new one."""
    service = build_steps()
    text = document(source) if source is not None else edit_text(None, service.document(step_id))
    entry = service.edit(EditStep(step_id, text, "user" if user else "project"))
    emit(StepDefinitionEntryResponse.model_validate(entry), describe)


LayerOption = Annotated[
    bool,
    typer.Option("--user", help="Delete from the user workflow store instead of the project's."),
]


def split_ref(ref: str) -> tuple[str, int | None]:
    """`ID` or `ID@VERSION`."""
    item_id, _, version = ref.partition("@")
    if version and not version.isdigit():
        raise InvalidUsage(f"{ref!r} is not ID or ID@VERSION.")
    return item_id, int(version) if version else None


@step_definition_app.command()
def delete(
    ref: Annotated[str, typer.Argument(help="STEP_ID (every version) or STEP_ID@VERSION.")],
    user: LayerOption = False,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Delete a step definition from the project (or user) workflow store. Refused while a workflow
    uses it."""
    step_id, version = split_ref(ref)
    layer = "user" if user else "project"
    deleted = build_steps().delete(DeleteStep(step_id, version, layer))
    emit(DeletedResponse.model_validate(deleted), describe_deleted)


@step_definition_app.command()
def prune(
    step_id: Annotated[str | None, typer.Argument(help="STEP_ID; omit for every step.")] = None,
    user: LayerOption = False,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Delete the old versions nothing uses, keeping the latest and any version a workflow pins."""
    layer = "user" if user else "project"
    pruned = build_steps().prune(PruneSteps(step_id, layer))
    emit(PrunedResponse.model_validate(pruned), describe_pruned)


@step_definition_app.command()
def latest(
    ref: Annotated[str, typer.Argument(help="STEP_ID or STEP_ID@VERSION.")],
    machine: JsonOption = False,
) -> None:
    """Say whether a step definition version is the latest; `label` is STEP_ID@latest when it is."""
    result = build_steps().latest(ref)
    emit(
        LatestResponse.model_validate(result),
        lambda r: f"{r.label} (version {r.version}, latest is {r.latest})",
    )


@step_definition_app.command()
def show(
    ref: Annotated[str, typer.Argument(help="STEP_ID or STEP_ID@VERSION.")],
    machine: JsonOption = False,
) -> None:
    """Show a step definition, where it comes from, what pins it and whether its tools are installed."""
    entry = build_steps().show(ref)
    emit(
        StepDefinitionEntryResponse.model_validate(entry),
        lambda r: describe(r) + "\n\nPrompt\n" + r.step.prompt,
    )


@step_definition_app.command("list")
def list_steps(machine: JsonOption = False) -> None:
    """List the latest version of every step definition across the project and user workflow stores."""
    entries = build_steps().list()
    emit(
        StepDefinitionListResponse(
            steps=tuple(StepDefinitionEntryResponse.model_validate(e) for e in entries)
        ),
        lambda r: (
            "\n".join(
                f"{e.step.id}@{e.step.version}\t{e.layer}\t{e.step.kind}\t{e.step.description}"
                for e in r.steps
            )
            or "No steps."
        ),
    )


@step_definition_app.command()
def validate(file: Path, machine: JsonOption = False) -> None:
    """Check a step definition file and its required skills and agents without saving it."""
    entry = build_steps().validate(document(file))
    emit(StepDefinitionEntryResponse.model_validate(entry), describe)


@step_definition_app.command()
def brief(
    ref: Annotated[str, typer.Argument(help="STEP_ID or STEP_ID@VERSION.")],
    request: Annotated[Path | None, typer.Option(help="The request document.")] = None,
    input_: Annotated[
        list[str] | None, typer.Option("--input", help="NAME=FILE for each declared input.")
    ] = None,
    param: Annotated[list[str] | None, typer.Option(help="NAME=VALUE overrides.")] = None,
    prior: Annotated[Path | None, typer.Option(help="Prior conclusions to include.")] = None,
    machine: JsonOption = False,
) -> None:
    """The brief is the full message an executor receives, not a summary: the step's
    instructions plus the task's request, inputs, parameters and checks.

    Preview it for a step definition: its prompt inside the fixed layout.
    """
    inputs = {k: document(Path(v)) for k, v in _pairs(input_, "--input").items()}
    command = RenderBrief(
        ref,
        request=document(request) if request else "",
        inputs=inputs,
        prior_conclusions=document(prior) if prior else "",
        params=_pairs(param, "--param"),
    )
    emit(BriefTextResponse.model_validate(build_steps().brief(command)), lambda r: r.content)
