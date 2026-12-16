"""Cross-plan readiness: pure functions over the plans of one program, no I/O."""

from collections.abc import Mapping
from dataclasses import dataclass

from orca_planner.bounded_context.planning.domain.entities.plan import Plan
from orca_planner.bounded_context.planning.domain.entities.program import Program
from orca_planner.exceptions.planning_errors import WorkflowGate
from orca_planner.shared.paths import conflicts

type Node = tuple[str, str]  # (plan, task or gate)


@dataclass(frozen=True, slots=True)
class TaskRef:
    plan: str
    task: str

    def __str__(self) -> str:
        return f"{self.plan}:{self.task}"

    @classmethod
    def parse(cls, text: str) -> "TaskRef":
        plan, _, task = text.partition(":")
        if not plan or not task:
            raise ValueError(f"A task reference looks like 'plan:task', not {text!r}.")
        return cls(plan, task)


@dataclass(frozen=True, slots=True)
class ImportedInput:
    name: str
    source: TaskRef  # the producing task
    reference: str  # that task's archived output from its completed attempt


def _producer(plans: Mapping[str, Plan], plan: str, output: str) -> str | None:
    found = plans[plan].producers(output)
    return found[0] if found else None


def _imports(
    program: Program, plans: Mapping[str, Plan], plan_id: str, task_id: str
) -> list[tuple[str, TaskRef]]:
    """The (output, producing task) pairs the task takes from other plans, in link order."""
    found: list[tuple[str, TaskRef]] = []
    for link in program.links_into(plan_id):
        if task_id not in plans[plan_id].importers(link.output):
            continue
        producer = _producer(plans, link.producer, link.output)
        if producer is not None:
            found.append((link.output, TaskRef(link.producer, producer)))
    return found


def _edges(program: Program, plans: Mapping[str, Plan]) -> dict[Node, set[Node]]:
    """The graph G: what each node waits for, in its plan and through imports."""
    graph: dict[Node, set[Node]] = {}
    for plan_id in program.plans:
        plan = plans[plan_id]
        for key in plan.order():
            graph[(plan_id, key)] = {
                (plan_id, dep)
                for dep in (
                    plan.tasks[key].definition.requires
                    if key in plan.tasks
                    else plan.gates[key].requires
                )
            }
        for link in program.links_into(plan_id):
            producer = _producer(plans, link.producer, link.output)
            if producer is None:
                continue
            for importer in plan.importers(link.output):
                node: str | None = importer
                while node is not None and node in plan.tasks:  # a split parent waits too
                    graph[(plan_id, node)].add((link.producer, producer))
                    node = plan.tasks[node].definition.split_from
    return graph


def _reach(graph: Mapping[Node, set[Node]], start: Node) -> set[Node]:
    seen: set[Node] = set()
    frontier = list(graph.get(start, ()))
    while frontier:
        node = frontier.pop()
        if node not in seen:
            seen.add(node)
            frontier.extend(graph.get(node, ()))
    return seen


def _blockers(
    program: Program,
    plans: Mapping[str, Plan],
    graph: Mapping[Node, set[Node]],
    plan_id: str,
    task_id: str,
) -> tuple[str, ...]:
    found: dict[str, None] = {}
    for _, source in _imports(program, plans, plan_id, task_id):
        if plans[source.plan].status(source.task) != "completed":
            found[str(source)] = None
    plan = plans[plan_id]
    writes = plan.tasks[task_id].definition.writes
    if writes:
        order = program.order()
        mine = _reach(graph, (plan_id, task_id))
        for other_id in order[: order.index(plan_id)]:
            other = plans[other_id]
            for key in other.order():
                task = other.tasks.get(key)
                if (
                    task is None
                    or task.children
                    or key in other.skipped
                    or not conflicts(writes, task.definition.writes)
                    or other.status(key) == "completed"
                    or (other_id, key) in mine
                    or (plan_id, task_id) in _reach(graph, (other_id, key))
                ):
                    continue
                found[f"{other_id}:{key}"] = None
    return tuple(found)


def _pending_leaf(plan: Plan, key: str) -> bool:
    return not plan.tasks[key].children and plan.status(key) == "pending"


def cross_blockers(program: Program, plans: Mapping[str, Plan]) -> dict[str, tuple[str, ...]]:
    """For every pending leaf task `plan:task` with cross-plan blockers, the refs it waits for.

    `plans` holds every plan of the program as read. Tasks with no cross-plan blocker are
    absent, as are skipped, split-parent, claimed, failed and completed tasks.
    """
    graph = _edges(program, plans)
    found: dict[str, tuple[str, ...]] = {}
    for plan_id in program.order():
        for key in plans[plan_id].tasks:
            if _pending_leaf(plans[plan_id], key) and (
                blockers := _blockers(program, plans, graph, plan_id, key)
            ):
                found[f"{plan_id}:{key}"] = blockers
    return found


def cross_blockers_of(
    program: Program, plans: Mapping[str, Plan], plan_id: str, task_id: str
) -> tuple[str, ...]:
    plan = plans[plan_id]
    if task_id not in plan.tasks or not _pending_leaf(plan, task_id):
        return ()
    return _blockers(program, plans, _edges(program, plans), plan_id, task_id)


def program_ready(program: Program, plans: Mapping[str, Plan]) -> tuple[str, ...]:
    """`plan:task` of every task that is locally ready and has no cross-plan blocker,
    in program order."""
    blocked = cross_blockers(program, plans)
    return tuple(
        f"{plan_id}:{key}"
        for plan_id in program.order()
        for key in plans[plan_id].ready
        if f"{plan_id}:{key}" not in blocked
    )


def imported_inputs(
    program: Program, plans: Mapping[str, Plan], plan_id: str, task_id: str
) -> dict[str, ImportedInput]:
    """The task's imported inputs, each resolved to the producing task's archived output.

    Raises WorkflowGate when a producer has not completed.
    """
    taken = _imports(program, plans, plan_id, task_id)
    waiting = [
        str(source) for _, source in taken if plans[source.plan].status(source.task) != "completed"
    ]
    if waiting:
        raise WorkflowGate(
            f"Task {task_id!r} is waiting on {waiting} in program {program.id!r}.",
            {"waiting_for": waiting, "program": program.id},
        )
    found: dict[str, ImportedInput] = {}
    for name, source in taken:
        delivered = plans[source.plan].delivery(source.task) or {}
        found[name] = ImportedInput(name, source, delivered[plans[source.plan].exported_name(name)])
    return found
