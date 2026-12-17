import asyncio
import re
from pathlib import Path
from typing import Annotated, cast

import typer

from orca_planner.bounded_context.planning.application.handlers.commands.bind_plan_handler import (
    BindPlan,
)
from orca_planner.bounded_context.planning.application.handlers.commands.compile_plan_handler import (
    CompilePlan,
)
from orca_planner.bounded_context.planning.application.handlers.commands.create_plan_handler import (
    CreatePlan,
)
from orca_planner.bounded_context.planning.application.handlers.commands.create_plan_with_task_handler import (
    CreatePlanWithTask,
)
from orca_planner.bounded_context.planning.application.handlers.commands.delete_plan_handler import (
    DeletePlan,
)
from orca_planner.bounded_context.planning.application.handlers.queries.list_plans_handler import (
    ListPlans,
)
from orca_planner.bounded_context.planning.application.handlers.queries.show_plan_handler import (
    ShowPlan,
)
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.documents import document, pairs
from orca_planner.interfaces.cli.errors import ConfirmationRequired, InvalidUsage
from orca_planner.interfaces.cli.options import JsonOption, PreviewYesOption, YesOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.deleted_plan_response import DeletedPlanResponse
from orca_planner.interfaces.cli.responses.plan_response import (
    PlanListResponse,
    PlanResponse,
)
from orca_planner.interfaces.cli.responses.workspace_response import (
    WorkspaceReceiptResponse,
    workspace_text,
)

plan_app = typer.Typer(no_args_is_help=True)


def describe(plan: PlanResponse) -> str:
    policy = "human in the loop" if plan.hitl else "no human in the loop"
    kind = "open" if plan.open else "compiled"
    count = len(plan.order)
    noun = "task" if count == 1 else "tasks"
    lines = [
        f"Plan {plan.id} ({plan.outcome})",
        f"{count} {noun}, {policy}, {kind}; done: {'yes' if plan.done else 'no'}",
    ]
    if not plan.order:
        return "\n".join(
            [
                *lines,
                "",
                f"No tasks yet. Add one: orca-planner task create TASK_ID REQUEST_FILE "
                f"--plan {plan.id} --workflow NAME --yes",
            ]
        )
    lines += ["", "Order: " + ", ".join(plan.order)]
    for link in plan.links:
        outputs = f": {', '.join(link.outputs)}" if link.outputs else ""
        lines.append(f"{link.from_task} -> {link.to_task} [{link.mode}]{outputs}")
    lines += ["", "Ready steps: " + (", ".join(plan.ready) or "none")]
    for task_id, task in plan.tasks.items():
        state = "finished" if task.finished else task.next_step
        lines += ["", f"{task_id} [{task.workflow}] ({state})"]
        for key, step in task.steps.items():
            waiting = f", waiting on {list(step.blockers)}" if step.blockers else ""
            lines.append(f"  {key}: {step.status}{waiting}")
    return "\n".join(lines)


@plan_app.command()
def compile(
    ctx: typer.Context,
    file: Path,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Validate a plan file, create every task in it and record the links."""
    command = CompilePlan(text=document(file), base=file.parent)
    dto = asyncio.run(cast(CliState, ctx.obj).build().compile_plan.handle(command))
    emit(PlanResponse.from_dto(dto), describe)


@plan_app.command()
def show(
    ctx: typer.Context,
    plan_id: str,
    mermaid: Annotated[
        bool, typer.Option("--mermaid", help="Print only the Mermaid diagram of the links.")
    ] = False,
    machine: JsonOption = False,
) -> None:
    """Show the plan: order, links, readiness across tasks and every task's steps."""
    dto = asyncio.run(cast(CliState, ctx.obj).build().show_plan.handle(ShowPlan(plan_id=plan_id)))
    response = PlanResponse.from_dto(dto)
    if mermaid and not machine:
        typer.echo(response.mermaid, nl=False)
        return
    emit(response, describe)


@plan_app.command()
def create(
    ctx: typer.Context,
    plan_id: str,
    request_file: Annotated[
        Path | None,
        typer.Argument(
            help="Request document. With it the plan gets one task named PLAN_ID; without it "
            "the plan starts empty."
        ),
    ] = None,
    *,
    hitl: Annotated[
        bool,
        typer.Option(
            "--hitl/--no-hitl",
            help="Required: put a person in the loop for every task of the plan or not "
            "(approvals and open decisions wait for them, or pass on evidence).",
        ),
    ],
    workflow: Annotated[
        str | None,
        typer.Option(help="Build the task from WORKFLOW or WORKFLOW@VERSION. Needs REQUEST_FILE."),
    ] = None,
    param: Annotated[
        list[str] | None,
        typer.Option(help="NAME=VALUE for a workflow parameter. Needs REQUEST_FILE."),
    ] = None,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Create an open plan. Without REQUEST_FILE the plan is empty and tasks are added later
    with `task create`; with it the plan has one task, named PLAN_ID, built from the request.
    Repeating it with the same settings returns `unchanged`; another `--hitl` is `plan_exists`."""
    handlers = cast(CliState, ctx.obj).build()
    if request_file is None:
        if workflow is not None or param:
            raise InvalidUsage("--workflow and --param need a REQUEST_FILE.")
        dto = asyncio.run(handlers.create_plan.handle(CreatePlan(plan_id, hitl)))
    else:
        command = CreatePlanWithTask(
            plan_id, document(request_file), hitl, workflow, pairs(param, "--param")
        )
        dto = asyncio.run(handlers.create_plan_with_task.handle(command))
    emit(PlanResponse.from_dto(dto), describe)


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


@plan_app.command()
def bind(
    ctx: typer.Context,
    plan_id: str,
    workspace: Annotated[
        str,
        typer.Option(
            help="The Orca workspace that coordinates the plan: its worktree ID (plain, or "
            "REPO_ID::ABSOLUTE_PATH as Orca prints it), or its absolute path."
        ),
    ],
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Record an Orca workspace as the plan's coordinator workspace, the receipt `orca start`
    saves, so that command returns it and opens no second workspace. Repeating it for the
    same workspace returns the receipt; another workspace is `plan_bound`, and a workspace
    that coordinates another plan is `workspace_bound`."""
    check_workspace(workspace)
    state = cast(CliState, ctx.obj)
    location = state.location()
    command = BindPlan(
        plan_id=plan_id,
        workspace=workspace,
        store=str(location.store),
        project=str(location.project),
        backend=location.backend,
    )
    dto = asyncio.run(state.build().bind_plan.handle(command))
    emit(WorkspaceReceiptResponse.model_validate(dto), workspace_text)


def _list_text(listing: PlanListResponse) -> str:
    if not listing.plans:
        return (
            "No plans yet. Create one with 'orca-planner plan create PLAN_ID "
            "--hitl|--no-hitl --yes'."
        )
    lines = []
    for plan in listing.plans:
        kind = "open" if plan.open else "sealed"
        policy = "hitl" if plan.hitl else "no-hitl"
        noun = "task" if plan.task_count == 1 else "tasks"
        lines.append(
            f"{plan.plan_id}  {kind}  {policy}  {plan.task_count} {noun}  "
            f"{plan.finished_count} finished"
        )
    return "\n".join(lines)


@plan_app.command(name="list")
def list_plans(ctx: typer.Context, machine: JsonOption = False) -> None:
    """List every plan with its kind, policy and how many of its tasks are finished."""
    dto = asyncio.run(cast(CliState, ctx.obj).build().list_plans.handle(ListPlans()))
    emit(PlanListResponse.model_validate(dto), _list_text)


def _deleted_text(response: DeletedPlanResponse) -> str:
    receipt = "workspace receipt removed" if response.receipt else "no workspace receipt"
    return (
        f"Deleted plan {response.plan_id}: {response.tasks} task(s), {response.links} link(s), "
        f"{response.evidence_files} evidence file(s), {response.pins} pin(s), "
        f"{response.runs} run record(s); {receipt}."
    )


@plan_app.command()
def delete(
    ctx: typer.Context,
    plan_id: str,
    force: Annotated[
        bool,
        typer.Option(
            "--force",
            help=(
                "Delete a plan that has tasks (finished or not) or a coordinator workspace. "
                "A claimed step is always refused."
            ),
        ),
    ] = False,
    yes: PreviewYesOption = False,
    machine: JsonOption = False,
) -> None:
    """Delete a plan with all its tasks: their events, evidence, the pins and run records
    that name them, and the plan's workspace receipt. Without --yes it lists what it would
    remove and exits 2. Repeating an interrupted delete finishes it."""
    dto = asyncio.run(
        cast(CliState, ctx.obj)
        .build()
        .delete_plan.handle(DeletePlan(id=plan_id, force=force, apply=yes))
    )
    if dto.outcome == "planned":
        raise ConfirmationRequired(
            f"Dry run, nothing was removed: deleting plan {dto.plan_id} would remove "
            f"{dto.tasks} task(s), {dto.links} link(s), {dto.evidence_files} evidence "
            f"file(s), {dto.pins} pin(s) and {dto.runs} run record(s)"
            f"{' and its workspace receipt' if dto.receipt else ''}.",
            metadata={
                "plan_id": dto.plan_id,
                "tasks": dto.tasks,
                "links": dto.links,
                "evidence_files": dto.evidence_files,
                "pins": dto.pins,
                "runs": dto.runs,
                "receipt": dto.receipt,
            },
        )
    emit(DeletedPlanResponse.model_validate(dto), _deleted_text)
