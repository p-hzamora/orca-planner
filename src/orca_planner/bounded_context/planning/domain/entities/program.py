from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from orca_planner.bounded_context.planning.domain.entities.plan import (
    PLAN_ID,
    Plan,
    require_text,
)
from orca_planner.exceptions.planning_errors import InvalidIdentifier, InvalidProgram

# Same grammar as plan IDs: lowercase, 1-64, path-safe.
PROGRAM_ID = PLAN_ID


@dataclass(frozen=True, slots=True, kw_only=True)
class Link:
    """Plan `consumer` takes `output` of plan `producer`."""

    producer: str
    consumer: str
    output: str


@dataclass(frozen=True, slots=True, kw_only=True)
class ProgramIssue:
    """One problem found while validating a program. Never raised alone."""

    message: str
    plan: str | None = None
    node: str | None = None  # a decision or task node inside the plan
    output: str | None = None

    def as_error(self) -> dict[str, object]:
        """The error shape of InvalidProgram; the parser adds `line`."""
        return {
            "plan": self.plan,
            "node": self.node,
            "output": self.output,
            "line": None,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class Program:
    """A set of plans linked by outputs. Immutable: a change means a new program.

    A compiled program is sealed: its plans come from one file. An `open` program starts empty
    (`Program.empty`) and grows one plan at a time (`with_plan`); a stored program without the
    key reads as compiled.
    """

    id: str
    hitl: bool  # one value for every plan in the program
    plans: tuple[str, ...]  # plan IDs in file order
    links: tuple[Link, ...]  # deduplicated, in file order; one link per output
    open: bool = False  # True when plans may still be added

    @classmethod
    def check(cls, plans: Sequence[str], links: Sequence[Link]) -> list[ProgramIssue]:
        """Structural issues, all of them."""
        issues: list[ProgramIssue] = []
        if not plans:
            issues.append(ProgramIssue(message="a program needs at least one plan"))
        seen: set[str] = set()
        for plan in plans:
            if not PLAN_ID.fullmatch(plan):
                issues.append(ProgramIssue(message="plan ID is not a valid identifier", plan=plan))
            if plan in seen:
                issues.append(ProgramIssue(message="plan is listed twice", plan=plan))
            seen.add(plan)
        successors: dict[str, set[str]] = {plan: set() for plan in seen}
        for link in links:
            unknown = [p for p in (link.producer, link.consumer) if p not in seen]
            for plan in unknown:
                issues.append(ProgramIssue(message="link names an unknown plan", plan=plan))
            if unknown:
                continue
            if link.producer == link.consumer:
                issues.append(
                    ProgramIssue(message="a plan cannot depend on itself", plan=link.producer)
                )
                continue
            successors[link.producer].add(link.consumer)
        for link in links:
            if not link.output.strip():
                issues.append(
                    ProgramIssue(message="link output must not be blank", plan=link.consumer)
                )
        for plan in dict.fromkeys(plans):
            if plan in cls._reachable(successors, plan):
                issues.append(ProgramIssue(message="is part of a dependency cycle", plan=plan))
        return issues

    @staticmethod
    def _reachable(successors: Mapping[str, set[str]], start: str) -> set[str]:
        found: set[str] = set()
        stack = list(successors.get(start, ()))
        while stack:
            node = stack.pop()
            if node not in found:
                found.add(node)
                stack.extend(successors.get(node, ()))
        return found

    @classmethod
    def create(
        cls, program_id: str, *, hitl: bool, plans: Sequence[str], links: Sequence[Link]
    ) -> "Program":
        """Validate the ID, then `check`; raise InvalidProgram listing every issue."""
        require_text(program_id, "Program ID")
        if not PROGRAM_ID.fullmatch(program_id):
            raise InvalidIdentifier("Program ID", program_id)
        if issues := cls.check(plans, links):
            raise InvalidProgram.of([issue.as_error() for issue in issues])
        return cls(
            id=program_id,
            hitl=hitl,
            plans=tuple(plans),
            links=tuple(dict.fromkeys(links)),
        )

    @classmethod
    def empty(cls, program_id: str, *, hitl: bool) -> "Program":
        """An open program with no plans; only the ID is checked."""
        require_text(program_id, "Program ID")
        if not PROGRAM_ID.fullmatch(program_id):
            raise InvalidIdentifier("Program ID", program_id)
        return cls(id=program_id, hitl=hitl, plans=(), links=(), open=True)

    def with_plan(self, plan_id: str, links: Sequence[Link]) -> "Program":
        """The program plus one plan and the links into it; raise InvalidProgram on any issue.

        Links may only point into the new plan from plans already here, so a cycle cannot
        form; the structural check still runs over the union.
        """
        issues = self.check([*self.plans, plan_id], [*self.links, *links])
        issues += [
            ProgramIssue(
                message="an added plan can only take outputs of the plans already in the program",
                plan=link.consumer,
                output=link.output,
            )
            for link in links
            if link.consumer != plan_id
        ]
        if issues:
            raise InvalidProgram.of([issue.as_error() for issue in issues])
        return replace(
            self,
            plans=(*self.plans, plan_id),
            links=tuple(dict.fromkeys((*self.links, *links))),
        )

    def check_outputs(self, plans: Mapping[str, Plan]) -> list[ProgramIssue]:
        """Link issues against plans compiled with this program's imports."""
        issues: list[ProgramIssue] = []
        for link in self.links:
            producer, consumer = plans.get(link.producer), plans.get(link.consumer)
            if producer is None:
                continue
            output = link.output
            ref = producer.workflow.ref if producer.workflow else "the plan"
            tasks = producer.producers(output)
            if not tasks:
                issues.append(
                    ProgramIssue(
                        message=f"{ref} declares no output {output!r}",
                        plan=link.producer,
                        output=output,
                    )
                )
                continue
            if len(tasks) > 1:
                issues.append(
                    ProgramIssue(
                        message=f"output {output!r} is declared by tasks {list(tasks)} of {ref}; "
                        "a link needs exactly one producing task",
                        plan=link.producer,
                        output=output,
                    )
                )
            elif producer.conditional(tasks[0]):
                issues.append(
                    ProgramIssue(
                        message=f"output {output!r} comes from task {tasks[0]!r}, which may not "
                        "run (skipped branch or open decision)",
                        plan=link.producer,
                        output=output,
                    )
                )
            if consumer is not None and not consumer.importers(output):
                issues.append(
                    ProgramIssue(
                        message=f"no task takes input {output!r}",
                        plan=link.consumer,
                        output=output,
                    )
                )
        return issues

    def order(self) -> tuple[str, ...]:
        """Topological order of plans, ties broken by position in `plans`."""
        waiting = {plan: {link.producer for link in self.links_into(plan)} for plan in self.plans}
        position = {plan: i for i, plan in enumerate(self.plans)}
        order: list[str] = []
        while ready := sorted(
            (p for p, deps in waiting.items() if not deps), key=position.__getitem__
        ):
            plan = ready[0]
            order.append(plan)
            del waiting[plan]
            for deps in waiting.values():
                deps.discard(plan)
        return tuple(order)

    def imports_of(self, plan: str) -> tuple[str, ...]:
        """Sorted unique outputs the plan consumes; the value for `Plan.imports`."""
        return tuple(sorted({link.output for link in self.links_into(plan)}))

    def links_into(self, plan: str) -> tuple[Link, ...]:
        return tuple(link for link in self.links if link.consumer == plan)

    def same_as(self, other: "Program") -> bool:
        """Same id, hitl and plans in the same order, and the same set of links."""
        return (self.id, self.hitl, self.plans, self.open) == (
            other.id,
            other.hitl,
            other.plans,
            other.open,
        ) and set(self.links) == set(other.links)
