"""Draw a task: steps and gates with their statuses, grouped by workflow instance.

A pure projection over `TaskDto`; it imports only the yaml-free drawing primitives.
"""

from collections.abc import Sequence

from orca_planner.bounded_context.planning.application.dtos.task_dto import TaskDto
from orca_planner.shared.mermaid_draw import DrawEdge, DrawGroup, Drawing, DrawNode, NodeKind


def aggregate(statuses: Sequence[str]) -> str:
    """Skipped steps do not count. 'k/N completed'; with failures 'k/N completed, F failed'."""
    counted = [s for s in statuses if s != "skipped"]
    text = f"{counted.count('completed')}/{len(counted)} completed"
    failed = counted.count("failed")
    return f"{text}, {failed} failed" if failed else text


def _owner(item: str, paths: Sequence[str]) -> str | None:
    """The deepest instance path that contains `item`, by id prefix."""
    best = [p for p in paths if item.startswith(f"{p}.")]
    return max(best, key=len) if best else None


def _parent(path: str) -> str | None:
    head, _, _ = path.rpartition(".")
    return head or None


def draw_task(task: TaskDto) -> Drawing:
    """Uses task.instances for groups (title = the 'id@v'), the id prefix for membership,
    StepDto.status and GateDto resolution for text, StepDto.spec.requires plus gate
    branches and loops for edges. Split children are not drawn (the parent shows `split`)."""
    paths = [p for p in task.instances if p]
    steps = {k: s for k, s in task.steps.items() if s.spec.split_from is None}
    nodes: list[DrawNode] = []
    edges: dict[tuple[str, str, str | None], None] = {}
    for key, step in steps.items():
        text: tuple[str, ...] = (key, step.status)
        if step.spec.role is not None:
            text = (*text, f"role:{step.spec.role} variant:{step.spec.variant}")
        nodes.append(DrawNode(key, "task", text, _owner(key, paths)))
    for key, gate in task.gates.items():
        kind: NodeKind = "approval" if gate.kind == "approval" else "decision"
        state = "skipped" if gate.skipped else gate.resolution or "pending"
        nodes.append(DrawNode(key, kind, (key, state), _owner(key, paths)))
    drawn = {n.id for n in nodes}
    for key, step in steps.items():
        for source in step.spec.requires:
            origin = task.gates.get(source)
            labels: list[str | None] = (
                [label for label, targets in origin.branches.items() if key in targets]
                if origin is not None
                else []
            )
            for label in labels or [None]:
                edges[(source, key, label)] = None
    for key, gate in task.gates.items():
        for source in gate.requires:
            edges[(source, key, None)] = None
        for label, targets in gate.loops.items():
            for target in targets:
                edges[(key, target, label)] = None
    groups = tuple(
        DrawGroup(
            id=path,
            title=task.instances[path],
            text=(
                path.rpartition(".")[2],
                task.instances[path],
                aggregate([s.status for k, s in steps.items() if k.startswith(f"{path}.")]),
            ),
            parent=_parent(path),
        )
        for path in paths
    )
    return Drawing(
        direction="TD",
        nodes=tuple(nodes),
        groups=groups,
        edges=tuple(DrawEdge(s, t, label) for (s, t, label) in edges if s in drawn and t in drawn),
    )
