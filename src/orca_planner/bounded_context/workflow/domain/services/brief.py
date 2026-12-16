"""The executor brief: every step prompt is wrapped in the same fixed layout.

Prompts are fixed text. Task data never goes into them; it goes into the sections around
them, in this order, and empty sections are left out.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Final

from orca_planner.bounded_context.workflow.domain.entities.step import PROFILES, Step
from orca_planner.exceptions.workflow_errors import InvalidParameter

SECTIONS = (
    "Role",
    "Instructions",
    "Request",
    "Inputs",
    "Prior conclusions",
    "Parameters",
    "Constraints",
    "Required skills and agents",
    "Optional skills and tools",
    "Done when",
)

OUTPUTS_WRITE_WHERE: Final = (
    "Write each output inside your own worktree or a temporary folder. Inputs are read-only: "
    "do not change them or write next to them. Write nothing under the plan store (the "
    "`.orca-planner/` folder that holds your inputs, or any other)."
)
OUTPUTS_REPORT_HOW: Final = (
    "Report each output by its name: a file or directory as its absolute path, code as "
    "`branch@sha` (the branch name, `@`, and the full sha of the commit that holds it), with "
    "nothing else in the value."
)


@dataclass(frozen=True, kw_only=True)
class BriefContext:
    request: str = ""
    inputs: Mapping[str, str] = field(default_factory=dict)
    prior_conclusions: str = ""
    params: Mapping[str, str] = field(default_factory=dict)
    constraints: tuple[str, ...] = ()
    title: str | None = None


def resolve_params(step: Step, given: Mapping[str, str]) -> dict[str, str]:
    if unknown := sorted(set(given) - set(step.params)):
        raise InvalidParameter(
            f"Step {step.id!r} has no parameters {unknown}.", {"known": sorted(step.params)}
        )
    values = {k: p.default for k, p in step.params.items()} | dict(given)
    if missing := sorted(k for k, v in values.items() if v is None):
        raise InvalidParameter(f"Step {step.id!r} needs values for {missing}.")
    return {k: v for k, v in values.items() if v is not None}


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items)


def render_brief(step: Step, context: BriefContext, *, check_params: bool = True) -> str:
    """The brief; tasks pass already-resolved parameters with check_params=False."""
    params = resolve_params(step, context.params) if check_params else dict(context.params)
    inputs = "\n\n".join(
        f"### {name}\n\n{context.inputs[name].strip() if name in context.inputs else '(not provided)'}"
        for name in step.inputs
    )
    constraints = [f"Change only: {', '.join(step.writes)}"] if step.writes else []
    if step.reads_forbidden:
        constraints.append(f"Do not read: {', '.join(step.reads_forbidden)}")
    profile = PROFILES.get(step.profile) if step.profile else None
    if profile is not None and profile.read_only:
        constraints.append("Change no files: this step reads and reports only")
    constraints.extend(context.constraints)
    if step.outputs:
        constraints.append(f"Hand back these outputs by name: {', '.join(step.outputs)}")
        constraints.extend((OUTPUTS_WRITE_WHERE, OUTPUTS_REPORT_HOW))
    required = [f"skill: {s}" for s in step.requires.skills]
    required += [f"agent: {a}" for a in step.requires.agents]
    required += [f"tool: {t}" for t in step.requires.tools]
    optional = [
        f"If the {t.kind} `{t.name}` is available: {t.use.strip()}"
        + (f" Otherwise: {t.otherwise.strip()}" if t.otherwise.strip() else "")
        for t in step.optional
    ]
    if required:
        intro = "Load or delegate to each of these before starting."
        if step.requires.skills or step.requires.agents:
            intro += (
                " If any listed skill or agent is not available, do not start the work; run "
                '`orca-planner step fail TASK STEP ASSIGNMENT "missing: skill X, agent Y" --yes` '
                "naming every missing one (or report that message to the coordinator if you "
                "cannot run it)."
            )
        required.insert(0, intro)
    bodies = {
        "Role": profile.role if profile else "",
        "Instructions": step.prompt.strip(),
        "Request": context.request.strip(),
        "Inputs": inputs,
        "Prior conclusions": context.prior_conclusions.strip(),
        "Parameters": _bullets([f"{k}: {v}" for k, v in sorted(params.items())]),
        "Constraints": _bullets(constraints),
        "Required skills and agents": (
            required[0] + "\n\n" + _bullets(required[1:]) if required else ""
        ),
        "Optional skills and tools": (
            "Use each of these only where you have it; when you do not, do what it says "
            "instead and do not stop.\n\n" + _bullets(optional)
            if optional
            else ""
        ),
        "Done when": "\n".join(f"{n}. {check}" for n, check in enumerate(step.done_when, 1)),
    }
    parts = [f"# {context.title or step.ref}: {step.description.strip()}"]
    parts += [f"## {name}\n\n{bodies[name]}" for name in SECTIONS if bodies[name]]
    return "\n\n".join(parts) + "\n"


DECISION = (
    "Make one decision for this task. Read the request and the inputs, then choose exactly "
    "one branch below. The branches you do not choose are skipped, with every node they lead "
    "to. Give a reason of one or two sentences that cites the evidence you relied on. If the "
    "evidence supports no branch, stop and report what is missing instead of guessing."
)


@dataclass(frozen=True, kw_only=True)
class DecisionContext:
    title: str
    description: str
    instructions: str
    branches: Mapping[str, tuple[str, ...]]
    loops: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    when: Mapping[str, str] = field(default_factory=dict)
    rounds: int = 0
    max_loops: int = 3
    request: str = ""
    inputs: tuple[str, ...] = ()
    record: str = ""


def render_decision_brief(context: DecisionContext) -> str:
    """The brief for an agent that makes a decision: the same idea as a step brief, with
    the branches in place of outputs and the resolve command in place of evidence."""
    bodies = {
        "Decision": DECISION,
        "Branches": _bullets([_branch(context, b) for b in context.branches]),
        "Instructions": context.instructions.strip(),
        "Request": context.request.strip(),
        "Inputs": _bullets(list(context.inputs)),
        "Answer": context.record,
    }
    parts = [f"# {context.title}: {context.description.strip()}"]
    parts += [f"## {name}\n\n{body}" for name, body in bodies.items() if body]
    return "\n\n".join(parts) + "\n"


def _branch(context: DecisionContext, label: str) -> str:
    """One branch: what it means, then where it leads, or back to where it loops."""
    parts = [f"`{label}`"]
    if meaning := context.when.get(label, "").strip():
        parts.append(f"when {meaning.rstrip('.')}.")
    if back := context.loops.get(label):
        if context.rounds >= context.max_loops:
            parts.append(
                f"Loops back to {', '.join(back)}, but its {context.max_loops} loops are used: "
                "do not choose it."
            )
        else:
            parts.append(
                f"Goes back to {', '.join(back)}: that work and everything after it runs "
                f"again (loop {context.rounds + 1} of {context.max_loops})."
            )
    if ahead := context.branches.get(label):
        parts.append(f"Leads to {', '.join(ahead)}.")
    elif not context.loops.get(label):
        parts.append("Leads nowhere further.")
    return " ".join(parts)
