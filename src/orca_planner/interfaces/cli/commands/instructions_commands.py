import asyncio
from collections.abc import Sequence
from typing import cast

import typer

from orca_planner.bounded_context.planning.application.handlers.queries.plan_instructions_handler import (
    PlanInstructions,
)
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.options import JsonOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.instructions_response import (
    ActionResponse,
    BlockedResponse,
    PlanInstructionsResponse,
)


def _body(
    protocol: Sequence[str], actions: Sequence[ActionResponse], blocked: Sequence[BlockedResponse]
) -> list[str]:
    lines = ["## Protocol", ""]
    lines.extend(f"{n}. {rule}" for n, rule in enumerate(protocol, 1))
    lines.extend(["", "## Actions"])
    for n, a in enumerate(actions, 1):
        where = f"[{a.task}] " if a.task else ""
        lines.extend(["", f"### {n}. {a.kind}: {where}{a.title}", ""])
        missing = [f"skill {name}" for name in a.missing_skills]
        missing += [f"agent {name}" for name in a.missing_agents]
        if missing:
            lines.append(f"- Missing on this machine: {', '.join(missing)}")
        for label, targets in a.options.items():
            lines.append(f"- Option `{label}` leads to: {', '.join(targets) or 'nothing further'}")
        lines.extend(["", "```sh", *a.commands, "```"])
    if not actions:
        lines.extend(["", "No action is ready."])
    if blocked:
        lines.extend(["", "## Blocked", ""])
        lines.extend(
            f"- `{f'{b.task}:' if b.task else ''}{b.node}` waits for: {', '.join(b.waiting_for)}"
            for b in blocked
        )
    return lines


def markdown(r: PlanInstructionsResponse) -> str:
    head = [f"# Coordinator instructions for plan {r.plan_id}", ""]
    return "\n".join(head + _body(r.protocol, r.actions, r.blocked))


def instructions(ctx: typer.Context, plan_id: str, machine: JsonOption = False) -> None:
    """Print the coordinator playbook for a plan: the ready steps of all its tasks."""
    handlers = cast(CliState, ctx.obj).build()
    dto = asyncio.run(handlers.plan_instructions.handle(PlanInstructions(plan_id=plan_id)))
    emit(PlanInstructionsResponse.model_validate(dto), markdown)
