import asyncio
from pathlib import Path
from typing import Annotated, cast

import typer

from orca_planner.bounded_context.planning.application.handlers.commands.create_task_handler import (
    CreateTask,
)
from orca_planner.bounded_context.planning.application.handlers.commands.delete_task_handler import (
    DeleteTask,
)
from orca_planner.bounded_context.planning.application.handlers.commands.edit_task_handler import (
    EditTask,
)
from orca_planner.bounded_context.planning.application.handlers.commands.workflow_handler import (
    SealTask,
    WorkflowCommand,
)
from orca_planner.bounded_context.planning.application.handlers.queries.list_tasks_handler import (
    ListTasks,
)
from orca_planner.bounded_context.planning.application.handlers.queries.show_task_handler import (
    ShowTask,
)
from orca_planner.bounded_context.planning.application.handlers.queries.task_events_handler import (
    TaskEvents,
)
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.commands.plan_commands import describe as describe_plan
from orca_planner.interfaces.cli.documents import document, pairs
from orca_planner.interfaces.cli.errors import ConfirmationRequired, InvalidUsage
from orca_planner.interfaces.cli.options import JsonOption, PreviewYesOption, YesOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.deleted_task_response import DeletedTaskResponse
from orca_planner.interfaces.cli.responses.edited_task_response import EditedTaskResponse
from orca_planner.interfaces.cli.responses.event_response import EventLogResponse
from orca_planner.interfaces.cli.responses.plan_response import PlanResponse
from orca_planner.interfaces.cli.responses.task_response import (
    TaskListResponse,
    TaskResponse,
)

task_app = typer.Typer(no_args_is_help=True)

ExpandOption = Annotated[
    list[str] | None,
    typer.Option(
        "--expand", help="Draw the sub-workflow at PATH as a subgraph; 'all' for every one."
    ),
]


def check_expand(wanted: tuple[str, ...], paths: tuple[str, ...]) -> None:
    """Refuse an --expand value that names no sub-workflow node (exit 2)."""
    for value in wanted:
        if value != "all" and value not in paths:
            raise InvalidUsage(
                f"No workflow node {value!r} to expand.", metadata={"valid": list(paths)}
            )


def _plan_line(plan_id: str | None) -> str:
    if plan_id is None:
        return "Plan: none. The task has no plan; rerunning the create adopts it."
    return f"Plan: {plan_id}"


def describe(task: TaskResponse) -> str:
    policy = "human in the loop" if task.hitl else "no human in the loop"
    source = f"workflow {task.workflow}" if task.workflow else "manual decomposition"
    lines = [
        f"Task {task.id} ({task.outcome})",
        _plan_line(task.plan_id),
        f"Built from {source}, {policy}",
        f"Next step: {task.next_step}",
        "",
        "Request",
        task.request,
    ]
    if task.params:
        lines += ["", "Parameters"] + [f"{k}: {v}" for k, v in task.params.items()]
    if task.steps:
        lines += ["", "Ready steps: " + (", ".join(task.ready) or "none")]
        lines += _step_tree(task, [k for k, s in task.steps.items() if not s.spec.split_from])
    for key, gate in task.gates.items():
        state = "skipped" if gate.skipped else gate.resolution or "open"
        lines.append(f"{key} [{gate.kind}]: {state}")
    lines += [f"Warning: {w}" for w in task.warnings]
    if task.pins:
        lines.append("Pins: " + ", ".join(task.pins))
    if task.mermaid:
        lines += ["", task.mermaid]
    return "\n".join(lines)


def _step_tree(task: TaskResponse, keys: list[str], depth: int = 0) -> list[str]:
    """Each step with its split children indented beneath it."""
    lines: list[str] = []
    for key in keys:
        step = task.steps[key]
        waiting = f", waiting on {list(step.blockers)}" if step.blockers else ""
        indent = "  " * depth
        bound = (
            f" [role:{step.spec.role} variant:{step.spec.variant} -> {step.spec.step_definition}]"
            if step.spec.role
            else ""
        )
        lines.append(f"{indent}{key}: {step.spec.objective}{bound} ({step.status}{waiting})")
        if step.children:
            lines.append(f"{indent}  split: {step.split_reason}")
            lines += _step_tree(task, list(step.children), depth + 1)
    return lines


def takes(values: list[str] | None) -> tuple[tuple[str, str], ...]:
    found: list[tuple[str, str]] = []
    for value in values or []:
        producer, sep, output = value.partition(":")
        if not sep or not producer or not output:
            raise InvalidUsage(f"--takes {value!r} must look like FROM_TASK:OUTPUT.")
        found.append((producer, output))
    return tuple(dict.fromkeys(found))


def apply(ctx: typer.Context, task_id: str, command: WorkflowCommand) -> None:
    result = asyncio.run(cast(CliState, ctx.obj).build().workflow.handle(task_id, command))
    emit(TaskResponse.model_validate(result), describe)


@task_app.command()
def create(
    ctx: typer.Context,
    task_id: str,
    request_file: Path,
    plan: Annotated[str, typer.Option(help="The open plan the task is added to.")],
    workflow: Annotated[
        str | None,
        typer.Option(
            help="Build the task from WORKFLOW or WORKFLOW@VERSION. Without it the task is "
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
            help="FROM_TASK:OUTPUT: the task takes that output of a task already in the "
            "plan. Repeat for several.",
        ),
    ] = None,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Create a task from a request file and add it to an open plan, with the same checks as
    `plan compile`. The task follows the plan's human-in-the-loop setting."""
    command = CreateTask(
        plan_id=plan,
        task_id=task_id,
        request=document(request_file),
        workflow=workflow,
        params=pairs(param, "--param"),
        takes=takes(takes_option),
    )
    dto = asyncio.run(cast(CliState, ctx.obj).build().create_task.handle(command))
    emit(PlanResponse.from_dto(dto), describe_plan)


@task_app.command()
def show(
    ctx: typer.Context,
    task_id: str,
    expand: ExpandOption = None,
    mermaid: Annotated[
        bool, typer.Option("--mermaid", help="Print only the Mermaid diagram.")
    ] = False,
    machine: JsonOption = False,
) -> None:
    """Show the task: policy, workflow, parameters, steps, gates and the next step."""
    wanted = tuple(expand or ())
    dto = asyncio.run(cast(CliState, ctx.obj).build().show_task.handle(ShowTask(task_id, wanted)))
    response = TaskResponse.model_validate(dto)
    check_expand(wanted, response.paths)
    if mermaid and not machine:
        typer.echo(response.mermaid, nl=False)
        return
    emit(response, describe)


def _list_text(listing: TaskListResponse) -> str:
    if not listing.tasks:
        return "No tasks yet. Create one with 'orca-planner task create'."
    lines = []
    for task in listing.tasks:
        done = task.statuses.get("completed", 0) + task.statuses.get("skipped", 0)
        total = sum(task.statuses.values())
        notes = [f"{done}/{total} done"]
        if task.statuses.get("failed"):
            notes.append(f"{task.statuses['failed']} failed")
        if task.waiting:
            notes.append("waiting: " + ", ".join(task.waiting))
        source = task.workflow or "manual"
        plan = f"plan: {task.plan_id}" if task.plan_id else "plan: none"
        lines.append(f"{task.id}  {source}  {task.next_step}  " + ", ".join(notes) + f"  {plan}")
    return "\n".join(lines)


@task_app.command(name="list")
def list_tasks(ctx: typer.Context, machine: JsonOption = False) -> None:
    """List every task with its progress, ready steps and the gates waiting for a person."""
    dto = asyncio.run(cast(CliState, ctx.obj).build().list_tasks.handle(ListTasks()))
    emit(TaskListResponse.model_validate(dto), _list_text)


def _events_text(log: EventLogResponse) -> str:
    lines = [f"Events of task {log.task_id}"]
    for event in log.events:
        detail = ", ".join(f"{k}={v}" for k, v in event.detail.items())
        node = f" {event.node}" if event.node else ""
        lines.append(f"{event.at} {event.kind}{node}" + (f" ({detail})" if detail else ""))
    return "\n".join(lines)


@task_app.command()
def events(ctx: typer.Context, task_id: str, machine: JsonOption = False) -> None:
    """Show the task's append-only transition log, oldest first."""
    dto = asyncio.run(cast(CliState, ctx.obj).build().task_events.handle(TaskEvents(task_id)))
    emit(EventLogResponse.model_validate(dto), _events_text)


def _edited_text(response: EditedTaskResponse) -> str:
    if response.outcome == "unchanged":
        return f"Task {response.id} (plan {response.plan_id}) is unchanged; nothing was saved."
    source = f"workflow {response.workflow}" if response.workflow else "manual decomposition"
    return f"Edited task {response.id} (plan {response.plan_id}); built from {source}."


@task_app.command()
def edit(
    ctx: typer.Context,
    task_id: str,
    request: Annotated[
        Path | None, typer.Option("--request", help="A file with the new request.")
    ] = None,
    workflow: Annotated[
        str | None,
        typer.Option(
            "--workflow",
            help="Build the task from WORKFLOW or WORKFLOW@VERSION; --param values are then "
            "taken from the command only.",
        ),
    ] = None,
    param: Annotated[
        list[str] | None,
        typer.Option(
            "--param",
            help="NAME=VALUE for a workflow parameter. Without --workflow it overrides the "
            "task's current value.",
        ),
    ] = None,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Change the request or workflow of a task in an open plan, before any step is claimed,
    delivered or decided. Repeating an edit that changes nothing returns `unchanged`."""
    if request is None and workflow is None and not param:
        raise InvalidUsage("Give at least one of --request, --workflow or --param.")
    command = EditTask(
        id=task_id,
        request=None if request is None else document(request),
        workflow=workflow,
        params=pairs(param, "--param"),
    )
    dto = asyncio.run(cast(CliState, ctx.obj).build().edit_task.handle(command))
    emit(EditedTaskResponse.model_validate(dto), _edited_text)


def _deleted_text(response: DeletedTaskResponse) -> str:
    return (
        f"Deleted task {response.task_id}: {response.evidence_files} evidence file(s), "
        f"{response.pins} pin(s), {response.runs} run record(s)."
    )


@task_app.command()
def delete(
    ctx: typer.Context,
    task_id: str,
    force: Annotated[
        bool,
        typer.Option(
            "--force",
            help=(
                "Delete a task that still has unfinished work. A task in a plan is always "
                "refused. Unlike 'workflow delete --force' (drops pins of a version), this "
                "concerns task progress."
            ),
        ),
    ] = False,
    yes: PreviewYesOption = False,
    machine: JsonOption = False,
) -> None:
    """Delete a task, its events, evidence, and the pins and run records that name it."""
    dto = asyncio.run(
        cast(CliState, ctx.obj)
        .build()
        .delete_task.handle(DeleteTask(id=task_id, force=force, apply=yes))
    )
    if dto.outcome == "planned":
        raise ConfirmationRequired(
            f"Dry run, nothing was removed: deleting task {dto.task_id} would remove "
            f"{dto.evidence_files} evidence file(s), {dto.pins} pin(s) and "
            f"{dto.runs} run record(s).",
            metadata={
                "task_id": dto.task_id,
                "evidence_files": dto.evidence_files,
                "pins": dto.pins,
                "runs": dto.runs,
            },
        )
    emit(DeletedTaskResponse.model_validate(dto), _deleted_text)


@task_app.command()
def seal(
    ctx: typer.Context, task_id: str, yes: YesOption = False, machine: JsonOption = False
) -> None:
    """Check all prerequisites and freeze the step graph."""
    apply(ctx, task_id, SealTask())
