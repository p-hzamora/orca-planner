from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.instructions_dto import (
    BlockedDto,
    ProgramInstructionsDto,
    StepDto,
)
from orca_planner.bounded_context.planning.application.dtos.orca_defaults_dto import (
    OrcaDefaultsDto,
)
from orca_planner.bounded_context.planning.application.handlers.queries.instructions_handler import (
    PROTOCOL,
    annotate,
    build,
)
from orca_planner.bounded_context.planning.application.ports.i_installed_capabilities import (
    IInstalledCapabilities,
)
from orca_planner.bounded_context.planning.application.ports.read_repositories import (
    IProgramReadRepository,
)
from orca_planner.utils import FrozenObject

PROGRAM_PROTOCOL = (
    *(rule.replace("instructions PLAN", "instructions --program PROGRAM") for rule in PROTOCOL),
    "Each step names its `plan`, and every command already carries that plan's ID. `plan show`, "
    "`instructions PLAN` and `task brief` are plan-local and may list a task that `claim` "
    "refuses; trust this response and `orca-planner program show PROGRAM`.",
)

OPEN_PROTOCOL = (
    "This program is open: it starts empty and grows one plan per request. When the user "
    "brings a request, save it to a file and run `orca-planner program add PROGRAM PLAN_ID "
    "REQUEST_FILE --workflow NAME[@VERSION] [--takes FROM_PLAN:OUTPUT ...] --yes`, then "
    "run `instructions --program PROGRAM` again to drive the new plan.",
)


class ProgramInstructions(FrozenObject):
    program_id: str


@dataclass
class ProgramInstructionsHandler:
    repository: IProgramReadRepository
    installed: IInstalledCapabilities
    defaults: OrcaDefaultsDto = OrcaDefaultsDto()

    async def handle(self, query: ProgramInstructions) -> ProgramInstructionsDto:
        dto = await self.repository.program(query.program_id)
        steps: list[StepDto] = []
        blocked: list[BlockedDto] = []
        for plan_id in dto.order:
            built = build(dto.plans[plan_id], done=False, defaults=self.defaults)
            checked = annotate(built.steps, dto.plans[plan_id], self.installed)
            steps.extend(s.model_copy(update={"plan": plan_id}) for s in checked)
            blocked.extend(
                b.model_copy(
                    update={
                        "plan": plan_id,
                        "waiting_for": tuple(
                            w if ":" in w else f"{plan_id}:{w}" for w in b.waiting_for
                        ),
                    }
                )
                for b in built.blocked
            )
        if not steps and not blocked and not dto.plans:
            steps.append(
                StepDto(
                    kind="wait",
                    plan=None,
                    node=None,
                    title="The program has no plans yet: wait for a request, then add a plan",
                    commands=(
                        f"orca-planner program add {dto.id} PLAN_ID REQUEST_FILE "
                        "--workflow NAME[@VERSION] --yes",
                    ),
                    options={},
                    blocked_by=(),
                )
            )
        elif not steps and not blocked:
            steps.append(
                StepDto(
                    kind="done",
                    plan=None,
                    node=None,
                    title="Program complete",
                    commands=(f"orca-planner program show {dto.id} --json",),
                    options={},
                    blocked_by=(),
                )
            )
        return ProgramInstructionsDto(
            program_id=dto.id,
            protocol=(*PROGRAM_PROTOCOL, *OPEN_PROTOCOL) if dto.open else PROGRAM_PROTOCOL,
            steps=tuple(steps),
            blocked=tuple(blocked),
        )
