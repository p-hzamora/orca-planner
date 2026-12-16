"""The plan aggregate: a set of tasks joined by links. It does not know the tasks themselves."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Final

from orca_planner.bounded_context.planning.domain.entities.identifiers import (
    ENTITY_ID,
    require_text,
)
from orca_planner.bounded_context.planning.domain.entities.link import Link, LinkMode
from orca_planner.exceptions.planning_errors import InvalidIdentifier, InvalidPlan

# Same grammar as task IDs: lowercase, 1-64, path-safe.
PLAN_ID: Final = ENTITY_ID


@dataclass(frozen=True, slots=True, kw_only=True)
class PlanIssue:
    """One problem found while validating a plan. Never raised alone."""

    message: str
    task: str | None = None
    node: str | None = None  # a decision or step node inside the task
    output: str | None = None

    def as_error(self) -> dict[str, object]:
        """The error shape of InvalidPlan; the parser adds `line`."""
        return {
            "task": self.task,
            "node": self.node,
            "output": self.output,
            "line": None,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class Plan:
    """A set of tasks joined by links. Immutable: a change means a new plan.

    A compiled plan is sealed: its tasks come from one file. An `open` plan starts empty
    (`Plan.empty`) and grows one task at a time (`with_task`).
    """

    id: str
    hitl: bool  # the policy; each task keeps a copy made when it is created
    tasks: tuple[str, ...]  # task IDs in file order
    links: tuple[Link, ...]  # in file order; at most one per (from_task, to_task)
    open: bool = False  # True when tasks may still be added

    @classmethod
    def check(
        cls, tasks: Sequence[str], links: Sequence[Link], *, require_tasks: bool = True
    ) -> list[PlanIssue]:
        """Structural issues, all of them.

        Args:
            tasks: Task IDs in plan order.
            links: The links between them.
            require_tasks: Whether an empty plan is an issue; an open plan is exempt.

        Returns:
            One issue per problem found; empty when the structure is sound.
        """
        issues: list[PlanIssue] = []
        if require_tasks and not tasks:
            issues.append(PlanIssue(message="a plan needs at least one task"))
        seen: set[str] = set()
        for task in tasks:
            if not ENTITY_ID.fullmatch(task):
                issues.append(PlanIssue(message="task ID is not a valid identifier", task=task))
            if task in seen:
                issues.append(PlanIssue(message="task is listed twice", task=task))
            seen.add(task)
        successors: dict[str, set[str]] = {task: set() for task in seen}
        pairs: set[tuple[str, str]] = set()
        for link in links:
            unknown = [t for t in (link.from_task, link.to_task) if t not in seen]
            for task in unknown:
                issues.append(PlanIssue(message="link names an unknown task", task=task))
            if unknown:
                continue
            if link.from_task == link.to_task:
                issues.append(
                    PlanIssue(message="a task cannot depend on itself", task=link.from_task)
                )
                continue
            pair = (link.from_task, link.to_task)
            if pair in pairs:
                issues.append(
                    PlanIssue(
                        message=f"link {link.from_task} -> {link.to_task} is declared twice",
                        task=link.to_task,
                    )
                )
                continue
            pairs.add(pair)
            successors[link.from_task].add(link.to_task)
        for link in links:
            if link.mode is LinkMode.AFTER_OUTPUT and not link.outputs:
                issues.append(
                    PlanIssue(
                        message=f"after-output link {link.from_task} -> {link.to_task} "
                        "needs at least one output",
                        task=link.to_task,
                    )
                )
            for output in link.outputs:
                if not output.strip():
                    issues.append(
                        PlanIssue(message="link output must not be blank", task=link.to_task)
                    )
        for task in dict.fromkeys(tasks):
            if task in cls._reachable(successors, task):
                issues.append(PlanIssue(message="is part of a dependency cycle", task=task))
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
        cls, plan_id: str, *, hitl: bool, tasks: Sequence[str], links: Sequence[Link]
    ) -> "Plan":
        """Validate the ID, then `check`; raise InvalidPlan listing every issue.

        Raises:
            EmptyDocument: If the plan ID is blank.
            InvalidIdentifier: If the plan ID breaks the identifier grammar.
            InvalidPlan: If the tasks and links have any structural issue.
        """
        require_text(plan_id, "Plan ID")
        if not PLAN_ID.fullmatch(plan_id):
            raise InvalidIdentifier("Plan ID", plan_id)
        if issues := cls.check(tasks, links):
            raise InvalidPlan.of([issue.as_error() for issue in issues])
        return cls(id=plan_id, hitl=hitl, tasks=tuple(tasks), links=tuple(links))

    @classmethod
    def empty(cls, plan_id: str, *, hitl: bool) -> "Plan":
        """An open plan with no tasks; only the ID is checked."""
        require_text(plan_id, "Plan ID")
        if not PLAN_ID.fullmatch(plan_id):
            raise InvalidIdentifier("Plan ID", plan_id)
        return cls(id=plan_id, hitl=hitl, tasks=(), links=(), open=True)

    def with_task(self, task_id: str, links: Sequence[Link]) -> "Plan":
        """The plan plus one task and the links into it; raise InvalidPlan on any issue.

        Links may only point into the new task from tasks already here, so a cycle cannot
        form; the structural check still runs over the union.
        """
        issues = self.check([*self.tasks, task_id], [*self.links, *links])
        issues += [
            PlanIssue(
                message="an added task can only take outputs of the tasks already in the plan",
                task=link.to_task,
                output=", ".join(link.outputs) or None,
            )
            for link in links
            if link.to_task != task_id
        ]
        if issues:
            raise InvalidPlan.of([issue.as_error() for issue in issues])
        return replace(self, tasks=(*self.tasks, task_id), links=(*self.links, *links))

    def order(self) -> tuple[str, ...]:
        """Topological order of tasks, ties broken by position in `tasks`."""
        waiting = {task: {link.from_task for link in self.links_into(task)} for task in self.tasks}
        position = {task: i for i, task in enumerate(self.tasks)}
        order: list[str] = []
        while ready := sorted(
            (t for t, deps in waiting.items() if not deps), key=position.__getitem__
        ):
            task = ready[0]
            order.append(task)
            del waiting[task]
            for deps in waiting.values():
                deps.discard(task)
        return tuple(order)

    def imports_of(self, task_id: str) -> tuple[str, ...]:
        """Sorted unique outputs the task consumes, in both modes; the value for `Task.imports`."""
        return tuple(sorted({o for link in self.links_into(task_id) for o in link.outputs}))

    def links_into(self, task_id: str) -> tuple[Link, ...]:
        """Links whose consumer is the task, in link order."""
        return tuple(link for link in self.links if link.to_task == task_id)

    def links_from(self, task_id: str) -> tuple[Link, ...]:
        """Links whose producer is the task, in link order."""
        return tuple(link for link in self.links if link.from_task == task_id)

    def same_as(self, other: "Plan") -> bool:
        """Same id, hitl and tasks in the same order, and the same set of links."""
        return (self.id, self.hitl, self.tasks, self.open) == (
            other.id,
            other.hitl,
            other.tasks,
            other.open,
        ) and set(self.links) == set(other.links)
