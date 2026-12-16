"""Helpers that turn one task into instruction actions; `PlanInstructionsHandler` composes them."""

import shlex

from orca_planner.bounded_context.planning.application.dtos.instructions_dto import (
    ActionDto,
    BlockedDto,
)
from orca_planner.bounded_context.planning.application.dtos.orca_defaults_dto import (
    OrcaDefaultsDto,
)
from orca_planner.bounded_context.planning.application.dtos.step_dto import (
    WorkerPreferenceDto,
)
from orca_planner.bounded_context.planning.application.dtos.task_dto import TaskDto
from orca_planner.bounded_context.planning.application.ports.i_installed_capabilities import (
    IInstalledCapabilities,
)
from orca_planner.bounded_context.planning.domain.entities.worker_preference import (
    with_default,
)
from orca_planner.exceptions.planning_errors import WorkflowGate

PROTOCOL = (
    "Run `orca-planner instructions PLAN --json` and act on every action in `actions`, in order.",
    "orca-planner never starts workers itself: for a dispatch action run its `orca-planner orca dispatch` command "
    "(replace <run-id> with your Orca run, and <repo> and <model>, when shown, with the repository "
    "and worker model; `[orca]` in .orca-planner/config.toml fills them in).",
    "Record every outcome in orca-planner before moving on: `orca-planner step complete` or `orca-planner step fail` "
    "for steps, `orca-planner decision resolve` for decisions and approvals.",
    "A decide action may be mapped to an Orca gate: create it, wait for its answer, then record "
    "the chosen option with `orca-planner decision resolve`.",
    "An approve action needs the user's answer: ask the user, and run `orca-planner decision resolve` "
    "only after they approve.",
    "After recording results, rerun `orca-planner instructions PLAN`. Repeat until the only action is "
    "`done`.",
    "After a coordinator restart, rerun `orca-planner instructions PLAN`; wait actions name the "
    "`orca-planner orca reconcile` command that recovers a dispatch without starting a second worker.",
)


def annotate(
    actions: tuple[ActionDto, ...], task: TaskDto, installed: IInstalledCapabilities
) -> tuple[ActionDto, ...]:
    """Name what each dispatch action's step requires and this machine does not have."""

    def checked(action: ActionDto) -> ActionDto:
        if action.kind != "dispatch" or action.node is None:
            return action
        spec = task.steps[action.node].spec
        missing = installed.missing(spec.skills, spec.agents)
        return action.model_copy(
            update={"missing_skills": missing.skills, "missing_agents": missing.agents}
        )

    return tuple(checked(a) for a in actions)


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
    task: TaskDto,
    *,
    held: frozenset[str] = frozenset(),
    defaults: OrcaDefaultsDto = NO_DEFAULTS,
) -> tuple[tuple[ActionDto, ...], tuple[BlockedDto, ...]]:
    """The actions and blocked nodes of one sealed task.

    `held` names pending steps another task of the plan holds back even though they list no
    blocker (an `after-task` producer that is not sealed yet); they are reported as blocked.

    Raises:
        WorkflowGate: If the task is not sealed.
    """
    if not task.sealed:
        raise WorkflowGate("Seal the step graph (or compile a harness) before asking for actions.")
    tid = task.id

    def waiting_on(requires: tuple[str, ...]) -> tuple[str, ...]:
        found: list[str] = []
        for dep in requires:
            if dep in task.gates:
                gate = task.gates[dep]
                if not gate.skipped and gate.resolution is None:
                    found.append(dep)
            elif task.steps[dep].status not in {"completed", "skipped"}:
                found.append(dep)
        return tuple(found)

    actions: list[ActionDto] = []
    blocked: list[BlockedDto] = []

    def action(
        kind: str,
        node: str | None,
        title: str,
        commands: list[str],
        options: dict[str, tuple[str, ...]] | None = None,
        worker: WorkerPreferenceDto | None = None,
    ) -> None:
        actions.append(
            ActionDto.model_validate(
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

    for key, step in task.steps.items():
        objective = step.spec.objective
        if step.status in {"completed", "skipped"}:
            continue
        current = step.attempts[-1] if step.attempts else None
        if step.status == "pending":
            if step.blockers or key in held:
                blocked.append(BlockedDto(node=key, waiting_for=step.blockers))
                continue
            assignment = f"{key}-{len(step.attempts) + 1}"
            action(
                "dispatch",
                key,
                f"Dispatch {key}: {objective}",
                [
                    " ".join(
                        part
                        for part in (
                            f"orca-planner orca dispatch {tid} {key} {assignment}",
                            "--run <run-id>",
                            dispatch_flags(defaults),
                            model_flags(step.spec.worker, defaults.worker),
                            "--yes",
                        )
                        if part
                    ),
                    f"orca-planner step brief {tid} {key} --json",
                    f"orca-planner step complete {tid} {key} {assignment} evidence.json --yes",
                    f'orca-planner step fail {tid} {key} {assignment} "<reason>" --yes',
                ],
                worker=step.spec.worker,
            )
        elif current is not None and step.status == "claimed":
            commands = []
            if current.dispatch is not None:
                commands.append(
                    f"orca-planner orca reconcile {tid} {key} {current.assignment} --yes"
                )
            commands += [
                f"orca-planner step complete {tid} {key} {current.assignment} evidence.json --yes",
                f'orca-planner step fail {tid} {key} {current.assignment} "<reason>" --yes',
            ]
            where = f" (dispatch {current.dispatch.dispatch_id})" if current.dispatch else ""
            action("wait", key, f"Wait for {key}{where}: {objective}", commands)
        elif current is not None:
            action(
                "retry",
                key,
                f"Retry {key}, which failed: {current.failure}",
                [f"orca-planner step retry {tid} {key} {current.assignment} --yes"],
            )

    for key, gate in task.gates.items():
        if gate.skipped or gate.resolution is not None:
            continue
        # Each option and where it leads, loops included (they lead back to earlier nodes).
        options = {o: gate.branches.get(o, ()) + gate.loops.get(o, ()) for o in gate.options}
        waiting = waiting_on(gate.requires)
        if waiting:
            blocked.append(BlockedDto(node=key, waiting_for=waiting))
        elif gate.kind == "decision" and gate.decider == "agent":
            action(
                "decide",
                key,
                f"{gate.label or key} (an agent decides from the decision brief)",
                [
                    f"orca-planner decision brief {tid} {key} --json",
                    f'orca-planner decision resolve {tid} {key} <option> --reason "<why>" --yes',
                ],
                options,
                worker=gate.worker,
            )
        elif gate.kind == "decision":
            action(
                "decide",
                key,
                gate.label or key,
                [f"orca-planner decision resolve {tid} {key} <option> --yes"],
                options,
            )
        else:
            action(
                "approve",
                key,
                gate.label or key,
                [
                    f"orca-planner decision resolve {tid} {key} {option} --yes"
                    for option in gate.options
                ],
                options if gate.branches else {"approved": ()},
            )

    return tuple(actions), tuple(blocked)
