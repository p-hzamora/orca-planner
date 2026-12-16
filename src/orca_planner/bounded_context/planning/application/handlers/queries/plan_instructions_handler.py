from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.instructions_dto import (
    ActionDto,
    BlockedDto,
    PlanInstructionsDto,
)
from orca_planner.bounded_context.planning.application.dtos.orca_defaults_dto import (
    OrcaDefaultsDto,
)
from orca_planner.bounded_context.planning.application.handlers.queries.task_instructions import (
    PROTOCOL,
    annotate,
    build,
)
from orca_planner.bounded_context.planning.application.ports.i_installed_capabilities import (
    IInstalledCapabilities,
)
from orca_planner.bounded_context.planning.application.ports.read_repositories import (
    IPlanReadRepository,
)
from orca_planner.utils import FrozenObject

PLAN_PROTOCOL = (
    *PROTOCOL,
    "Each action names its `task`, and every command already carries that task's ID. "
    "`task show` and `step brief` are task-local and may list a step that `claim` refuses; "
    "trust this response and `orca-planner plan show PLAN`.",
)

OPEN_PROTOCOL = (
    "This plan is open: it starts empty and grows one task per request. When the user "
    "brings a request, save it to a file and run `orca-planner task create TASK_ID "
    "REQUEST_FILE --plan PLAN --workflow NAME[@VERSION] [--takes FROM_TASK:OUTPUT ...] "
    "--yes`, then run `instructions PLAN` again to drive the new task.",
)


class PlanInstructions(FrozenObject):
    plan_id: str


@dataclass
class PlanInstructionsHandler:
    repository: IPlanReadRepository
    installed: IInstalledCapabilities
    defaults: OrcaDefaultsDto = OrcaDefaultsDto()

    async def handle(self, query: PlanInstructions) -> PlanInstructionsDto:
        dto = await self.repository.plan(query.plan_id)
        actions: list[ActionDto] = []
        blocked: list[BlockedDto] = []
        for task_id in dto.order:
            task = dto.tasks[task_id]
            held = frozenset(
                ref.partition(":")[2] for ref in dto.blocked if ref.startswith(f"{task_id}:")
            )
            built_actions, built_blocked = build(task, held=held, defaults=self.defaults)
            checked = annotate(built_actions, task, self.installed)
            actions.extend(a.model_copy(update={"task": task_id}) for a in checked)
            blocked.extend(
                b.model_copy(
                    update={
                        "task": task_id,
                        "waiting_for": tuple(
                            w if ":" in w else f"{task_id}:{w}" for w in b.waiting_for
                        ),
                    }
                )
                for b in built_blocked
            )
        if not actions and not blocked and not dto.tasks:
            actions.append(
                ActionDto(
                    kind="wait",
                    task=None,
                    node=None,
                    title="The plan has no tasks yet: wait for a request, then create a task",
                    commands=(
                        f"orca-planner task create TASK_ID REQUEST_FILE --plan {dto.id} "
                        "--workflow NAME[@VERSION] --yes",
                    ),
                    options={},
                    blocked_by=(),
                )
            )
        elif not actions and not blocked:
            actions.append(
                ActionDto(
                    kind="done",
                    task=None,
                    node=None,
                    title="Plan complete",
                    commands=(f"orca-planner plan show {dto.id} --json",),
                    options={},
                    blocked_by=(),
                )
            )
        return PlanInstructionsDto(
            plan_id=dto.id,
            protocol=(*PLAN_PROTOCOL, *OPEN_PROTOCOL) if dto.open else PLAN_PROTOCOL,
            actions=tuple(actions),
            blocked=tuple(blocked),
        )
