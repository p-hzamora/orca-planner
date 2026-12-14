import asyncio
from collections.abc import Sequence
from typing import Annotated, cast

import typer

from orca_planner.bounded_context.planning.application.handlers.queries.instructions_handler import (
    PlanInstructions,
)
from orca_planner.bounded_context.planning.application.handlers.queries.program_instructions_handler import (
    ProgramInstructions,
)
from orca_planner.interfaces.cli.bootstrap import CliState
from orca_planner.interfaces.cli.errors import InvalidUsage
from orca_planner.interfaces.cli.options import JsonOption
from orca_planner.interfaces.cli.output import emit
from orca_planner.interfaces.cli.responses.instructions_response import (
    BlockedResponse,
    InstructionsResponse,
    ProgramInstructionsResponse,
    StepResponse,
)


def _body(
    protocol: Sequence[str], steps: Sequence[StepResponse], blocked: Sequence[BlockedResponse]
) -> list[str]:
    lines = ["## Protocol", ""]
    lines.extend(f"{n}. {rule}" for n, rule in enumerate(protocol, 1))
    lines.extend(["", "## Steps"])
    for n, s in enumerate(steps, 1):
        where = f"[{s.plan}] " if s.plan else ""
        lines.extend(["", f"### {n}. {s.kind}: {where}{s.title}", ""])
        missing = [f"skill {name}" for name in s.missing_skills]
        missing += [f"agent {name}" for name in s.missing_agents]
        if missing:
            lines.append(f"- Missing on this machine: {', '.join(missing)}")
        for label, targets in s.options.items():
            lines.append(f"- Option `{label}` leads to: {', '.join(targets) or 'nothing further'}")
        lines.extend(["", "```sh", *s.commands, "```"])
    if not steps:
        lines.extend(["", "No step is ready."])
    if blocked:
        lines.extend(["", "## Blocked", ""])
        lines.extend(
            f"- `{f'{b.plan}:' if b.plan else ''}{b.node}` waits for: {', '.join(b.waiting_for)}"
            for b in blocked
        )
    return lines


def markdown(r: InstructionsResponse) -> str:
    head = [f"# Coordinator instructions for plan {r.plan_id}", ""]
    return "\n".join(head + _body(r.protocol, r.steps, r.blocked))


def program_markdown(r: ProgramInstructionsResponse) -> str:
    head = [f"# Coordinator instructions for program {r.program_id}", ""]
    return "\n".join(head + _body(r.protocol, r.steps, r.blocked))


def instructions(
    ctx: typer.Context,
    plan_id: Annotated[str | None, typer.Argument()] = None,
    program: Annotated[str | None, typer.Option("--program", help="Program ID.")] = None,
    machine: JsonOption = False,
) -> None:
    """Print the coordinator playbook for a plan, or for every plan of a program."""
    if (plan_id is None) == (program is None):
        raise InvalidUsage("Give exactly one of PLAN_ID or --program PROGRAM_ID.")
    handlers = cast(CliState, ctx.obj).build()
    if program is not None:
        dto = asyncio.run(
            handlers.program_instructions.handle(ProgramInstructions(program_id=program))
        )
        emit(ProgramInstructionsResponse.model_validate(dto), program_markdown)
        return
    assert plan_id is not None
    plan_dto = asyncio.run(handlers.instructions.handle(PlanInstructions(plan_id=plan_id)))
    emit(InstructionsResponse.model_validate(plan_dto), markdown)
