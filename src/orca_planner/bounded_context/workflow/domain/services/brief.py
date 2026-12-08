"""The executor brief: every step prompt is wrapped in the same fixed layout.

Prompts are fixed text. Plan data never goes into them; it goes into the sections around
them, in this order, and empty sections are left out.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field

from orca_planner.bounded_context.workflow.domain.entities.step import Step
from orca_planner.exceptions.workflow_errors import InvalidParameter

SECTIONS = (
    "Instructions",
    "Request",
    "Inputs",
    "Prior conclusions",
    "Parameters",
    "Constraints",
    "Required skills and agents",
    "Done when",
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
    """The brief; plans pass already-resolved parameters with check_params=False."""
    params = resolve_params(step, context.params) if check_params else dict(context.params)
    inputs = "\n\n".join(
        f"### {name}\n\n{context.inputs[name].strip() if name in context.inputs else '(not provided)'}"
        for name in step.inputs
    )
    constraints = [f"Change only: {', '.join(step.writes)}"] if step.writes else []
    if step.reads_forbidden:
        constraints.append(f"Do not read: {', '.join(step.reads_forbidden)}")
    constraints.extend(context.constraints)
    if step.outputs:
        constraints.append(f"Hand back these outputs by name: {', '.join(step.outputs)}")
    required = [f"skill: {s}" for s in step.requires.skills]
    required += [f"agent: {a}" for a in step.requires.agents]
    if required:
        required.insert(0, "Load or delegate to each of these before starting.")
    bodies = {
        "Instructions": step.prompt.strip(),
        "Request": context.request.strip(),
        "Inputs": inputs,
        "Prior conclusions": context.prior_conclusions.strip(),
        "Parameters": _bullets([f"{k}: {v}" for k, v in sorted(params.items())]),
        "Constraints": _bullets(constraints),
        "Required skills and agents": (
            required[0] + "\n\n" + _bullets(required[1:]) if required else ""
        ),
        "Done when": "\n".join(f"{n}. {check}" for n, check in enumerate(step.done_when, 1)),
    }
    parts = [f"# {context.title or step.ref}: {step.description.strip()}"]
    parts += [f"## {name}\n\n{bodies[name]}" for name in SECTIONS if bodies[name]]
    return "\n\n".join(parts) + "\n"
