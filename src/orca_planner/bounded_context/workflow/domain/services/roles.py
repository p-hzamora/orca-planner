"""Roles and variants: choosing the step that implements a role, and keeping every variant
of a role interchangeable. Pure domain logic: callers pass the stored candidates."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal

from orca_planner.bounded_context.workflow.domain.entities.step import RoleRef, Step
from orca_planner.exceptions.base import PlannerError
from orca_planner.exceptions.workflow_errors import InvalidStep, UnknownStep


@dataclass(frozen=True, slots=True)
class RoleMiss:
    """Why no single step implements a role variant."""

    kind: Literal["unknown", "ambiguous"]
    role: str
    variant: str
    steps: tuple[str, ...] = ()

    def reason(self) -> str:
        if self.kind == "unknown":
            return f"no step implements role {self.role!r} with variant {self.variant!r}"
        return (
            f"role {self.role!r} variant {self.variant!r} is implemented by more than one step "
            f"in the same layer: {list(self.steps)}"
        )

    def error(self, node: str | None = None) -> PlannerError:
        metadata: dict[str, object] = {"role": self.role, "variant": self.variant}
        if node is not None:
            metadata["node"] = node
        where = f"Node {node!r}: " if node is not None else ""
        message = f"{where}{self.reason()}."
        if self.kind == "unknown":
            return UnknownStep(message, metadata)
        return InvalidStep(message, metadata | {"steps": list(self.steps)})


RoleLookup = Callable[[RoleRef, str], Step | RoleMiss]


def select_variant(
    role: str, variant: str, matches: Sequence[tuple[str, Step]], layers: Sequence[str]
) -> Step | RoleMiss:
    """The step for (role, variant): the earliest layer that holds one wins; two distinct
    step ids in that layer are ambiguous. Within one id the highest version wins."""
    found = [
        (layer, step)
        for layer, step in matches
        if step.implements == role and step.variant == variant
    ]
    for layer in layers:
        latest: dict[str, Step] = {}
        for held, step in found:
            if held == layer and (step.id not in latest or step.version > latest[step.id].version):
                latest[step.id] = step
        if len(latest) > 1:
            return RoleMiss("ambiguous", role, variant, tuple(sorted(latest)))
        if latest:
            return next(iter(latest.values()))
    return RoleMiss("unknown", role, variant)


def effective_variants(
    role: str, matches: Sequence[tuple[str, Step]], layers: Sequence[str]
) -> dict[str, Step]:
    """Each variant of the role that resolves to exactly one step, by variant key."""
    variants = dict.fromkeys(
        step.variant for _, step in matches if step.implements == role and step.variant
    )
    found: dict[str, Step] = {}
    for variant in variants:
        chosen = select_variant(role, variant, matches, layers)
        if isinstance(chosen, Step):
            found[variant] = chosen
    return found


def _difference(name: str, mine: tuple[str, ...], theirs: tuple[str, ...]) -> str:
    extra, missing = sorted(set(mine) - set(theirs)), sorted(set(theirs) - set(mine))
    parts = [f"{name} {sorted(mine)} differ from {sorted(theirs)}"]
    if extra:
        parts.append(f"extra {extra}")
    if missing:
        parts.append(f"missing {missing}")
    return ": ".join([parts[0], ", ".join(parts[1:])])


def interface_problems(candidate: Step, siblings: Sequence[Step]) -> list[str]:
    """Every difference in inputs or outputs (compared as sets) between the candidate and
    the other variants of its role."""
    found: list[str] = []
    for other in siblings:
        for name in ("inputs", "outputs"):
            mine: tuple[str, ...] = getattr(candidate, name)
            theirs: tuple[str, ...] = getattr(other, name)
            if set(mine) != set(theirs):
                found.append(
                    f"variant {candidate.variant!r} and variant {other.variant!r} "
                    f"({other.id}@{other.version}) of role {candidate.implements!r} must have "
                    f"the same {name}; " + _difference(name, mine, theirs)
                )
    return found
