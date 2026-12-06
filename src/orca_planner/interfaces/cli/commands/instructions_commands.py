import asyncio
from typing import cast

import typer

from orca_planner.bounded_context.planning.application.handlers.queries.instructions_handler import (
    PlanInstructions,
)
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.options import JsonOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.instructions_response import InstructionsResponse


def markdown(r: InstructionsResponse) -> str:
    lines = [f"# Coordinator instructions for plan {r.plan_id}", "", "## Protocol", ""]
    lines.extend(f"{n}. {rule}" for n, rule in enumerate(r.protocol, 1))
    lines.extend(["", "## Steps"])
    for n, s in enumerate(r.steps, 1):
        lines.extend(["", f"### {n}. {s.kind}: {s.title}", ""])
        for label, targets in s.options.items():
            lines.append(f"- Option `{label}` leads to: {', '.join(targets) or 'nothing further'}")
        lines.extend(["", "```sh", *s.commands, "```"])
    if not r.steps:
        lines.extend(["", "No step is ready."])
    if r.blocked:
        lines.extend(["", "## Blocked", ""])
        lines.extend(f"- `{b.node}` waits for: {', '.join(b.waiting_for)}" for b in r.blocked)
    return "\n".join(lines)


def instructions(ctx: typer.Context, plan_id: str, machine: JsonOption = False) -> None:
    """Print the coordinator playbook for the plan's current state."""
    dto = asyncio.run(
        cast(CliState, ctx.obj).build().instructions.handle(PlanInstructions(plan_id=plan_id))
    )
    emit(InstructionsResponse.model_validate(dto), markdown)
