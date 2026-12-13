import asyncio
from pathlib import Path
from typing import Annotated, cast

import typer

from orca_planner.bounded_context.planning.application.handlers.commands.create_plan_handler import (
    CreatePlan,
)
from orca_planner.bounded_context.planning.application.handlers.commands.delete_plan_handler import (
    DeletePlan,
)
from orca_planner.bounded_context.planning.application.handlers.queries.list_plans_handler import (
    ListPlans,
)
from orca_planner.bounded_context.planning.application.handlers.queries.plan_events_handler import (
    PlanEvents,
)
from orca_planner.bounded_context.planning.application.handlers.queries.show_plan_handler import (
    ShowPlan,
)
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.errors import (
    ConfirmationRequired,
    InvalidUsage,
    UnreadableDocument,
)
from orca_planner.interfaces.cli.options import JsonOption, PreviewYesOption, YesOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.deleted_plan_response import DeletedPlanResponse
from orca_planner.interfaces.cli.responses.event_response import EventLogResponse
from orca_planner.interfaces.cli.responses.plan_response import (
    PlanListResponse,
    PlanResponse,
)

plan_app = typer.Typer(no_args_is_help=True)


def document(path: Path) -> str:
    try:
        return path.read_bytes().decode("utf-8")
    except (OSError, UnicodeError) as error:
        raise UnreadableDocument(f"Cannot read {path}.") from error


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


def describe(plan: PlanResponse) -> str:
    policy = "human in the loop" if plan.hitl else "no human in the loop"
    source = f"workflow {plan.workflow}" if plan.workflow else "manual decomposition"
    lines = [
        f"Plan {plan.id} ({plan.outcome})",
        f"Built from {source}, {policy}",
        f"Next step: {plan.next_step}",
        "",
        "Request",
        plan.request,
    ]
    if plan.params:
        lines += ["", "Parameters"] + [f"{k}: {v}" for k, v in plan.params.items()]
    if plan.tasks:
        lines += ["", "Ready tasks: " + (", ".join(plan.ready) or "none")]
        lines += _task_tree(plan, [k for k, t in plan.tasks.items() if not t.definition.split_from])
    for key, gate in plan.gates.items():
        state = "skipped" if gate.skipped else gate.resolution or "open"
        lines.append(f"{key} [{gate.kind}]: {state}")
    lines += [f"Warning: {w}" for w in plan.warnings]
    if plan.pins:
        lines.append("Pins: " + ", ".join(plan.pins))
    if plan.mermaid:
        lines += ["", plan.mermaid]
    return "\n".join(lines)


def _task_tree(plan: PlanResponse, keys: list[str], depth: int = 0) -> list[str]:
    """Each task with its split children indented beneath it."""
    lines: list[str] = []
    for key in keys:
        task = plan.tasks[key]
        waiting = f", waiting on {list(task.blockers)}" if task.blockers else ""
        indent = "  " * depth
        bound = (
            f" [role:{task.definition.role} variant:{task.definition.variant} "
            f"-> {task.definition.step}]"
            if task.definition.role
            else ""
        )
        lines.append(f"{indent}{key}: {task.definition.objective}{bound} ({task.status}{waiting})")
        if task.children:
            lines.append(f"{indent}  split: {task.split_reason}")
            lines += _task_tree(plan, list(task.children), depth + 1)
    return lines


def pairs(values: list[str] | None, label: str) -> dict[str, str]:
    found: dict[str, str] = {}
    for value in values or []:
        key, sep, rest = value.partition("=")
        if not sep or not key:
            raise InvalidUsage(f"{label} {value!r} must look like NAME=VALUE.")
        found[key] = rest
    return found


@plan_app.command()
def create(
    ctx: typer.Context,
    plan_id: str,
    request_file: Path,
    hitl: Annotated[
        bool,
        typer.Option(
            "--hitl/--no-hitl",
            help="Required: put a person in the loop (approvals and open decisions wait "
            "for them) or not (approvals pass on evidence, decisions must be settled).",
        ),
    ],
    workflow: Annotated[
        str | None, typer.Option(help="Build the plan from WORKFLOW or WORKFLOW@VERSION.")
    ] = None,
    param: Annotated[
        list[str] | None, typer.Option(help="NAME=VALUE for a workflow parameter.")
    ] = None,
    yes: YesOption = False,
    machine: JsonOption = False,
) -> None:
    """Capture a request and build its plan, from a workflow or for manual decomposition."""
    command = CreatePlan(plan_id, document(request_file), hitl, workflow, pairs(param, "--param"))
    dto = asyncio.run(cast(CliState, ctx.obj).build().create.handle(command))
    emit(PlanResponse.model_validate(dto), describe)


@plan_app.command()
def show(
    ctx: typer.Context,
    plan_id: str,
    expand: ExpandOption = None,
    mermaid: Annotated[
        bool, typer.Option("--mermaid", help="Print only the Mermaid diagram.")
    ] = False,
    machine: JsonOption = False,
) -> None:
    """Show the plan: policy, workflow, parameters, tasks, gates and the next step."""
    wanted = tuple(expand or ())
    dto = asyncio.run(cast(CliState, ctx.obj).build().show.handle(ShowPlan(plan_id, wanted)))
    response = PlanResponse.model_validate(dto)
    check_expand(wanted, response.paths)
    if mermaid and not machine:
        typer.echo(response.mermaid, nl=False)
        return
    emit(response, describe)


def _list_text(listing: PlanListResponse) -> str:
    if not listing.plans:
        return "No plans yet. Create one with 'orca-planner plan create'."
    lines = []
    for plan in listing.plans:
        done = plan.statuses.get("completed", 0) + plan.statuses.get("skipped", 0)
        total = sum(plan.statuses.values())
        notes = [f"{done}/{total} done"]
        if plan.statuses.get("failed"):
            notes.append(f"{plan.statuses['failed']} failed")
        if plan.waiting:
            notes.append("waiting: " + ", ".join(plan.waiting))
        source = plan.workflow or "manual"
        lines.append(f"{plan.id}  {source}  {plan.next_step}  " + ", ".join(notes))
    return "\n".join(lines)


@plan_app.command(name="list")
def list_plans(ctx: typer.Context, machine: JsonOption = False) -> None:
    """List every plan with its progress, ready tasks and the gates waiting for a person."""
    dto = asyncio.run(cast(CliState, ctx.obj).build().list_plans.handle(ListPlans()))
    emit(PlanListResponse.model_validate(dto), _list_text)


def _events_text(log: EventLogResponse) -> str:
    lines = [f"Events of plan {log.plan_id}"]
    for event in log.events:
        detail = ", ".join(f"{k}={v}" for k, v in event.detail.items())
        node = f" {event.node}" if event.node else ""
        lines.append(f"{event.at} {event.kind}{node}" + (f" ({detail})" if detail else ""))
    return "\n".join(lines)


@plan_app.command()
def events(ctx: typer.Context, plan_id: str, machine: JsonOption = False) -> None:
    """Show the plan's append-only transition log, oldest first."""
    dto = asyncio.run(cast(CliState, ctx.obj).build().events.handle(PlanEvents(plan_id)))
    emit(EventLogResponse.model_validate(dto), _events_text)


def _deleted_text(response: DeletedPlanResponse) -> str:
    return (
        f"Deleted plan {response.plan_id}: {response.evidence_files} evidence file(s), "
        f"{response.pins} pin(s), {response.runs} run record(s)."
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
                "Delete a plan that still has unfinished work. A plan in a program is still "
                "refused. Unlike 'workflow delete --force' (drops pins of a version), this "
                "concerns plan progress."
            ),
        ),
    ] = False,
    yes: PreviewYesOption = False,
    machine: JsonOption = False,
) -> None:
    """Delete a plan, its events, evidence, and the pins and run records that name it."""
    dto = asyncio.run(
        cast(CliState, ctx.obj)
        .build()
        .delete_plan.handle(DeletePlan(id=plan_id, force=force, apply=yes))
    )
    if dto.outcome == "planned":
        raise ConfirmationRequired(
            f"Dry run, nothing was removed: deleting plan {dto.plan_id} would remove "
            f"{dto.evidence_files} evidence file(s), {dto.pins} pin(s) and "
            f"{dto.runs} run record(s).",
            metadata={
                "plan_id": dto.plan_id,
                "evidence_files": dto.evidence_files,
                "pins": dto.pins,
                "runs": dto.runs,
            },
        )
    emit(DeletedPlanResponse.model_validate(dto), _deleted_text)
