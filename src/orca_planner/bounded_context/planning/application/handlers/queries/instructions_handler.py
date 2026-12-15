import shlex
from dataclasses import dataclass

from orca_planner.bounded_context.planning.application.dtos.instructions_dto import (
    BlockedDto,
    InstructionsDto,
    StepDto,
)
from orca_planner.bounded_context.planning.application.dtos.orca_defaults_dto import (
    OrcaDefaultsDto,
)
from orca_planner.bounded_context.planning.application.dtos.plan_dto import PlanDto
from orca_planner.bounded_context.planning.application.dtos.task_dto import (
    WorkerPreferenceDto,
)
from orca_planner.bounded_context.planning.application.ports.i_installed_capabilities import (
    IInstalledCapabilities,
)
from orca_planner.bounded_context.planning.application.ports.read_repositories import (
    IPlanReadRepository,
)
from orca_planner.bounded_context.planning.domain.entities.worker_preference import (
    with_default,
)
from orca_planner.exceptions.planning_errors import WorkflowGate
from orca_planner.utils import FrozenObject

PROTOCOL = (
    "Run `orca-planner instructions PLAN --json` and act on every step in `steps`, in order.",
    "orca-planner never starts workers itself: for a dispatch step run its `orca-planner orca dispatch` command "
    "(replace <run-id> with your Orca run, and <repo> and <model>, when shown, with the repository "
    "and worker model; `[orca]` in .orca-planner/config.toml fills them in).",
    "Record every outcome in orca-planner before moving on: `orca-planner task complete` or `orca-planner task fail` "
    "for tasks, `orca-planner decision resolve` for decisions and approvals.",
    "A decide step may be mapped to an Orca gate: create it, wait for its answer, then record "
    "the chosen option with `orca-planner decision resolve`.",
    "An approve step needs the user's answer: ask the user, and run `orca-planner decision resolve` "
    "only after they approve.",
    "After recording results, rerun `orca-planner instructions PLAN`. Repeat until the only step is "
    "`done`.",
    "After a coordinator restart, rerun `orca-planner instructions PLAN`; wait steps name the "
    "`orca-planner orca reconcile` command that recovers a dispatch without starting a second worker.",
)


class PlanInstructions(FrozenObject):
    plan_id: str


@dataclass
class PlanInstructionsHandler:
    repository: IPlanReadRepository
    installed: IInstalledCapabilities
    defaults: OrcaDefaultsDto = OrcaDefaultsDto()

    async def handle(self, query: PlanInstructions) -> InstructionsDto:
        plan = await self.repository.show(query.plan_id)
        built = build(plan, defaults=self.defaults)
        return built.model_copy(update={"steps": annotate(built.steps, plan, self.installed)})


def annotate(
    steps: tuple[StepDto, ...], plan: PlanDto, installed: IInstalledCapabilities
) -> tuple[StepDto, ...]:
    """Name what each dispatch step's task requires and this machine does not have."""

    def checked(step: StepDto) -> StepDto:
        if step.kind != "dispatch" or step.node is None:
            return step
        definition = plan.tasks[step.node].definition
        missing = installed.missing(definition.skills, definition.agents)
        return step.model_copy(
            update={"missing_skills": missing.skills, "missing_agents": missing.agents}
        )

    return tuple(checked(s) for s in steps)


def model_flags(
    worker: WorkerPreferenceDto | None, default: WorkerPreferenceDto | None = None
) -> str:
    """`--model M[ --effort E]` from the declared worker, else the project default; the
    `<model>` placeholder when no model resolves. Values are shell-quoted; the model is not
    validated here."""
    preference = with_default(
        worker.to_preference() if worker else None,
        default.to_preference() if default else None,
    )
    model = preference.model if preference else None
    effort = preference.effort if preference else None
    flags = f"--model {shlex.quote(model) if model else '<model>'}"
    return flags + (f" --effort {shlex.quote(effort)}" if effort else "")


def dispatch_flags(defaults: OrcaDefaultsDto) -> str:
    """Placement-dependent dispatch flags, joined by one space; empty when none apply.

    `--repo` (the project default, else the `<repo>` placeholder) only for a top-level
    placement; `--base` when set and the placement creates a worktree.
    """
    placement = defaults.placement
    parts: list[str] = []
    if placement.needs_repo:
        parts.append(f"--repo {shlex.quote(defaults.repo) if defaults.repo else '<repo>'}")
    if defaults.base and placement.accepts_creation_flags:
        parts.append(f"--base {shlex.quote(defaults.base)}")
    return " ".join(parts)


NO_DEFAULTS = OrcaDefaultsDto()


def build(
    plan: PlanDto, *, done: bool = True, defaults: OrcaDefaultsDto = NO_DEFAULTS
) -> InstructionsDto:
    if not plan.sealed:
        raise WorkflowGate("Seal the task graph (or compile a harness) before asking for steps.")
    pid = plan.id

    def waiting_on(requires: tuple[str, ...]) -> tuple[str, ...]:
        found: list[str] = []
        for dep in requires:
            if dep in plan.gates:
                gate = plan.gates[dep]
                if not gate.skipped and gate.resolution is None:
                    found.append(dep)
            elif plan.tasks[dep].status not in {"completed", "skipped"}:
                found.append(dep)
        return tuple(found)

    steps: list[StepDto] = []
    blocked: list[BlockedDto] = []

    def step(
        kind: str,
        node: str | None,
        title: str,
        commands: list[str],
        options: dict[str, tuple[str, ...]] | None = None,
        worker: WorkerPreferenceDto | None = None,
    ) -> None:
        steps.append(
            StepDto.model_validate(
                {
                    "kind": kind,
                    "node": node,
                    "title": title,
                    "commands": commands,
                    "options": options or {},
                    "blocked_by": (),
                    "worker": worker,
                }
            )
        )

    for key, task in plan.tasks.items():
        objective = task.definition.objective
        if task.status in {"completed", "skipped"}:
            continue
        current = task.attempts[-1] if task.attempts else None
        if task.status == "pending":
            if task.blockers:
                blocked.append(BlockedDto(node=key, waiting_for=task.blockers))
                continue
            assignment = f"{key}-{len(task.attempts) + 1}"
            step(
                "dispatch",
                key,
                f"Dispatch {key}: {objective}",
                [
                    " ".join(
                        part
                        for part in (
                            f"orca-planner orca dispatch {pid} {key} {assignment}",
                            "--run <run-id>",
                            dispatch_flags(defaults),
                            model_flags(task.definition.worker, defaults.worker),
                            "--yes",
                        )
                        if part
                    ),
                    f"orca-planner task brief {pid} {key} --json",
                    f"orca-planner task complete {pid} {key} {assignment} evidence.json --yes",
                    f'orca-planner task fail {pid} {key} {assignment} "<reason>" --yes',
                ],
                worker=task.definition.worker,
            )
        elif current is not None and task.status == "claimed":
            commands = []
            if current.dispatch is not None:
                commands.append(
                    f"orca-planner orca reconcile {pid} {key} {current.assignment} --yes"
                )
            commands += [
                f"orca-planner task complete {pid} {key} {current.assignment} evidence.json --yes",
                f'orca-planner task fail {pid} {key} {current.assignment} "<reason>" --yes',
            ]
            where = f" (dispatch {current.dispatch.dispatch_id})" if current.dispatch else ""
            step("wait", key, f"Wait for {key}{where}: {objective}", commands)
        elif current is not None:
            step(
                "retry",
                key,
                f"Retry {key}, which failed: {current.failure}",
                [f"orca-planner task retry {pid} {key} {current.assignment} --yes"],
            )

    for key, gate in plan.gates.items():
        if gate.skipped or gate.resolution is not None:
            continue
        # Each option and where it leads, loops included (they lead back to earlier nodes).
        options = {o: gate.branches.get(o, ()) + gate.loops.get(o, ()) for o in gate.options}
        waiting = waiting_on(gate.requires)
        if waiting:
            blocked.append(BlockedDto(node=key, waiting_for=waiting))
        elif gate.kind == "decision" and gate.decider == "agent":
            step(
                "decide",
                key,
                f"{gate.label or key} (an agent decides from the decision brief)",
                [
                    f"orca-planner decision brief {pid} {key} --json",
                    f'orca-planner decision resolve {pid} {key} <option> --reason "<why>" --yes',
                ],
                options,
                worker=gate.worker,
            )
        elif gate.kind == "decision":
            step(
                "decide",
                key,
                gate.label or key,
                [f"orca-planner decision resolve {pid} {key} <option> --yes"],
                options,
            )
        else:
            step(
                "approve",
                key,
                gate.label or key,
                [
                    f"orca-planner decision resolve {pid} {key} {option} --yes"
                    for option in gate.options
                ],
                options if gate.branches else {"approved": ()},
            )

    if done and not steps and not blocked:
        step("done", None, "Plan complete", [f"orca-planner plan show {pid} --json"])
    return InstructionsDto(
        plan_id=pid, protocol=PROTOCOL, steps=tuple(steps), blocked=tuple(blocked)
    )
