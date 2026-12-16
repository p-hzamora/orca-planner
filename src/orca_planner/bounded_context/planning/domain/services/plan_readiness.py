"""Cross-task readiness: pure functions over the tasks of one plan, no I/O.

A link in `after-output` mode makes only the steps that import a listed output wait, for the
one step that produces it. A link in `after-task` mode makes every pending leaf step of the
consumer wait until the producer task is finished: sealed, with every step and gate completed
or skipped. The mode is read from the `Link` the plan holds.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from orca_planner.bounded_context.planning.domain.entities.link import Link, LinkMode
from orca_planner.bounded_context.planning.domain.entities.plan import Plan, PlanIssue
from orca_planner.bounded_context.planning.domain.entities.task import Task
from orca_planner.exceptions.planning_errors import WorkflowGate
from orca_planner.shared.paths import conflicts

type Node = tuple[str, str]  # (task, step or gate)


@dataclass(frozen=True, slots=True)
class StepRef:
    task: str
    step: str

    def __str__(self) -> str:
        return f"{self.task}:{self.step}"

    @classmethod
    def parse(cls, text: str) -> "StepRef":
        parts = text.split(":")
        if len(parts) != 2 or not all(part.strip() for part in parts):
            raise ValueError(f"A step reference looks like 'task:step', not {text!r}.")
        return cls(*parts)


@dataclass(frozen=True, slots=True)
class ImportedInput:
    name: str
    source: StepRef  # the producing step
    reference: str  # that step's archived output from its completed attempt


def _producer(tasks: Mapping[str, Task], task: str, output: str) -> str | None:
    found = tasks[task].producers(output)
    return found[0] if found else None


def _unfinished(task: Task) -> tuple[str, ...]:
    """What keeps a task from being finished, as node IDs in the task's own order.

    Open gates and leaf steps that are not completed (pending, claimed or failed). A split
    step is covered by its children; a skipped node counts as done.
    """
    skipped = task.skipped
    found: list[str] = []
    for key in task.order():
        if key in skipped:
            continue
        gate = task.gates.get(key)
        if gate is not None:
            if gate.resolution is None:
                found.append(key)
            continue
        step = task.steps[key]
        if not step.children and task.status(key) != "completed":
            found.append(key)
    return tuple(found)


def _finished(task: Task) -> bool:
    """Whether the task is sealed and every step and gate is completed or skipped."""
    return task.finished and not _unfinished(task)


def _imports(
    plan: Plan, tasks: Mapping[str, Task], task_id: str, step_id: str
) -> list[tuple[str, StepRef]]:
    """The (output, producing step) pairs the step takes from other tasks, in link order."""
    found: list[tuple[str, StepRef]] = []
    for link in plan.links_into(task_id):
        for output in link.outputs:
            if step_id not in tasks[task_id].importers(output):
                continue
            producer = _producer(tasks, link.from_task, output)
            if producer is not None:
                found.append((output, StepRef(link.from_task, producer)))
    return found


def _edges(plan: Plan, tasks: Mapping[str, Task]) -> dict[Node, set[Node]]:
    """The graph G: what each node waits for, in its task and through links."""
    graph: dict[Node, set[Node]] = {}
    for task_id in plan.tasks:
        task = tasks[task_id]
        for key in task.order():
            requires = (
                task.steps[key].spec.requires if key in task.steps else task.gates[key].requires
            )
            graph[(task_id, key)] = {(task_id, dep) for dep in requires}
    for task_id in plan.tasks:
        task = tasks[task_id]
        for link in plan.links_into(task_id):
            if link.mode is LinkMode.AFTER_TASK:
                producers = {(link.from_task, key) for key in tasks[link.from_task].order()}
                for key in task.order():
                    graph[(task_id, key)] |= producers
            for output in link.outputs:
                producer = _producer(tasks, link.from_task, output)
                if producer is None:
                    continue
                for importer in task.importers(output):
                    node: str | None = importer
                    while node is not None and node in task.steps:  # a split parent waits too
                        graph[(task_id, node)].add((link.from_task, producer))
                        node = task.steps[node].spec.split_from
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


def _link_waits(
    plan: Plan, tasks: Mapping[str, Task], task_id: str, step_id: str
) -> tuple[str, ...] | None:
    """What the links into a task make one of its leaf steps wait for.

    `None`: no link holds the step back. A tuple: the `TASK:NODE` refs it waits for, link by
    link in link order and, inside an `after-task` link, in the producer's `order()`. The
    tuple is empty when an `after-task` producer is not sealed and has nothing pending.
    """
    found: dict[str, None] = {}
    held = False
    for link in plan.links_into(task_id):
        if link.mode is LinkMode.AFTER_TASK:
            producer = tasks[link.from_task]
            if not _finished(producer):
                held = True
                found.update(
                    dict.fromkeys(f"{link.from_task}:{key}" for key in _unfinished(producer))
                )
            continue
        for output in link.outputs:
            if step_id not in tasks[task_id].importers(output):
                continue
            source = _producer(tasks, link.from_task, output)
            if source is not None and tasks[link.from_task].status(source) != "completed":
                held = True
                found[f"{link.from_task}:{source}"] = None
    return tuple(found) if held else None


def _blockers(
    plan: Plan,
    tasks: Mapping[str, Task],
    graph: Mapping[Node, set[Node]],
    task_id: str,
    step_id: str,
) -> tuple[str, ...] | None:
    waits = _link_waits(plan, tasks, task_id, step_id)
    found: dict[str, None] = dict.fromkeys(waits or ())
    held = waits is not None
    writes = tasks[task_id].steps[step_id].spec.writes
    if writes:
        order = plan.order()
        mine = _reach(graph, (task_id, step_id))
        for other_id in order[: order.index(task_id)]:
            other = tasks[other_id]
            for key in other.order():
                step = other.steps.get(key)
                if (
                    step is None
                    or step.children
                    or key in other.skipped
                    or not conflicts(writes, step.spec.writes)
                    or other.status(key) == "completed"
                    or (other_id, key) in mine
                    or (task_id, step_id) in _reach(graph, (other_id, key))
                ):
                    continue
                held = True
                found[f"{other_id}:{key}"] = None
    return tuple(found) if held else None


def _pending_leaf(task: Task, key: str) -> bool:
    return not task.steps[key].children and task.status(key) == "pending"


def check_link_outputs(plan: Plan, tasks: Mapping[str, Task]) -> list[PlanIssue]:
    """Link issues against tasks compiled with this plan's imports.

    A link names outputs only if it lists some; an `after-task` link with none is not checked.
    """
    issues: list[PlanIssue] = []
    for link in plan.links:
        producer, consumer = tasks.get(link.from_task), tasks.get(link.to_task)
        if producer is None:
            continue
        for output in link.outputs:
            issues += _check_output(link, output, producer, consumer)
    return issues


def _check_output(
    link: Link, output: str, producer: Task, consumer: Task | None
) -> list[PlanIssue]:
    ref = producer.workflow.ref if producer.workflow else "the task"
    steps = producer.producers(output)
    issues: list[PlanIssue] = []
    if not steps:
        return [
            PlanIssue(
                message=f"{ref} declares no output {output!r}", task=link.from_task, output=output
            )
        ]
    if len(steps) > 1:
        issues.append(
            PlanIssue(
                message=f"output {output!r} is declared by steps {list(steps)} of {ref}; "
                "a link needs exactly one producing step",
                task=link.from_task,
                output=output,
            )
        )
    elif producer.conditional(steps[0]):
        issues.append(
            PlanIssue(
                message=f"output {output!r} comes from step {steps[0]!r}, which may not "
                "run (skipped branch or open decision)",
                task=link.from_task,
                output=output,
            )
        )
    if consumer is not None and not consumer.importers(output):
        issues.append(
            PlanIssue(message=f"no step takes input {output!r}", task=link.to_task, output=output)
        )
    return issues


def cross_blockers(plan: Plan, tasks: Mapping[str, Task]) -> dict[str, tuple[str, ...]]:
    """For every pending leaf step `task:step` held back by another task, the refs it waits for.

    `tasks` holds every task of the plan as read. Steps with no cross-task blocker are
    absent, as are skipped, split-parent, claimed, failed and completed steps. A step held by
    an unsealed `after-task` producer with nothing pending maps to an empty tuple.
    """
    graph = _edges(plan, tasks)
    found: dict[str, tuple[str, ...]] = {}
    for task_id in plan.order():
        for key in tasks[task_id].steps:
            if not _pending_leaf(tasks[task_id], key):
                continue
            blockers = _blockers(plan, tasks, graph, task_id, key)
            if blockers is not None:
                found[f"{task_id}:{key}"] = blockers
    return found


def cross_blockers_of(
    plan: Plan, tasks: Mapping[str, Task], task_id: str, step_id: str
) -> tuple[str, ...]:
    """The refs one step waits for in other tasks; empty when nothing holds it back."""
    task = tasks[task_id]
    if step_id not in task.steps or not _pending_leaf(task, step_id):
        return ()
    return _blockers(plan, tasks, _edges(plan, tasks), task_id, step_id) or ()


def plan_ready(plan: Plan, tasks: Mapping[str, Task]) -> tuple[str, ...]:
    """`task:step` of every step that is locally ready and has no cross-task blocker,
    in plan order."""
    blocked = cross_blockers(plan, tasks)
    return tuple(
        f"{task_id}:{key}"
        for task_id in plan.order()
        for key in tasks[task_id].ready
        if f"{task_id}:{key}" not in blocked
    )


def imported_inputs(
    plan: Plan, tasks: Mapping[str, Task], task_id: str, step_id: str
) -> dict[str, ImportedInput]:
    """The step's imported inputs, each resolved to the producing step's archived output.

    Raises:
        WorkflowGate: When a producer has not completed (`after-task`: when the producer
            task is not finished). Carries `waiting_for` and the plan ID.
    """
    waiting = _link_waits(plan, tasks, task_id, step_id)
    if waiting is not None:
        raise WorkflowGate(
            f"Step {step_id!r} is waiting on {list(waiting)} in plan {plan.id!r}.",
            {"waiting_for": list(waiting), "plan": plan.id},
        )
    found: dict[str, ImportedInput] = {}
    for name, source in _imports(plan, tasks, task_id, step_id):
        producer = tasks[source.task]
        delivered = producer.delivery(source.step) or {}
        found[name] = ImportedInput(name, source, delivered[producer.exported_name(name)])
    return found
