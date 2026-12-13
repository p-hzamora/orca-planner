"""Draw a workflow: its nodes and sub-workflow groups, as the yaml-free `Drawing` primitives.

Pure domain logic. Nodes and groups come from the flat structure of the instance tree;
edges come from `Expansion.edges()`. A workflow node that does not resolve (or any workflow
node, when no tree is given) is a collapsed group with no children.
"""

from orca_planner.bounded_context.workflow.domain.entities.step import RoleRef
from orca_planner.bounded_context.workflow.domain.entities.workflow import Workflow, WorkflowNode
from orca_planner.bounded_context.workflow.domain.services.composition import (
    Instance,
    expand,
    flat_id,
)
from orca_planner.shared.mermaid_draw import DrawEdge, DrawGroup, Drawing, DrawNode, NodeKind

_KINDS: dict[str, NodeKind] = {"task": "task", "decision": "decision", "approval": "approval"}


def _direction(workflow: Workflow) -> str:
    header = workflow.diagram.strip().splitlines()[0].split() if workflow.diagram.strip() else []
    return header[1] if len(header) > 1 else "TD"


def _label(node: WorkflowNode) -> str:
    return node.label or node.key


def _parent(path: str) -> str | None:
    head, _, _ = path.rpartition(".")
    return head or None


def _ends(instance: Instance, key: str, *, entry: bool) -> tuple[str, ...]:
    """The flat IDs a node stands for: itself, or the entry or exit nodes of its sub-workflow."""
    child = instance.children.get(key)
    if child is None:
        return (flat_id(instance.path, key),)
    workflow = child.workflow
    loops = workflow.loops()
    roots = [
        k
        for k in workflow.nodes
        if (
            not workflow.predecessors(k)
            if entry
            else not any(e.source == k and (k, e.target) not in loops for e in workflow.edges)
        )
    ]
    return tuple(dict.fromkeys(i for k in roots for i in _ends(child, k, entry=entry)))


def draw_workflow(workflow: Workflow, tree: Instance | None) -> Drawing:
    """Nodes and groups from the flat structure (`expand(tree, None)`); edges from
    `Expansion.edges()`. With no tree, every workflow node is a group that cannot be expanded."""
    root = tree or Instance("", workflow, None, {}, {})
    expansion = expand(root, None)
    nodes: list[DrawNode] = []
    for flat in expansion.nodes:
        text = [_label(flat.node), str(flat.node.uses)]
        if isinstance(flat.node.uses, RoleRef):
            text = [_label(flat.node), f"role:{flat.node.uses}", f"variant: {flat.node.variant}"]
        if "." in flat.id:
            text.append(flat.id)
        nodes.append(
            DrawNode(
                id=flat.id,
                kind=_KINDS[flat.node.kind],
                text=tuple(text),
                parent=flat.path or None,
            )
        )
    groups: list[DrawGroup] = []
    edges: dict[tuple[str, str, str | None], None] = dict.fromkeys(expansion.edges())
    for instance in root.walk():
        if instance.using is not None:
            groups.append(
                DrawGroup(
                    id=instance.path,
                    title=instance.ref,
                    text=(_label(instance.using), instance.ref),
                    parent=_parent(instance.path),
                )
            )
        for key, node in instance.workflow.nodes.items():
            if node.kind != "workflow" or key in instance.children:
                continue
            path = flat_id(instance.path, key)
            groups.append(
                DrawGroup(
                    id=path,
                    title=str(node.uses),
                    text=(_label(node), str(node.uses)),
                    parent=instance.path or None,
                )
            )
            for edge in instance.workflow.edges:
                if node.key not in (edge.source, edge.target):
                    continue
                sources = (
                    (path,) if edge.source == key else _ends(instance, edge.source, entry=False)
                )
                targets = (
                    (path,) if edge.target == key else _ends(instance, edge.target, entry=True)
                )
                for source in sources:
                    for target in targets:
                        edges[(source, target, edge.label)] = None
    return Drawing(
        direction=_direction(workflow),
        nodes=tuple(nodes),
        groups=tuple(groups),
        edges=tuple(DrawEdge(s, t, label) for s, t, label in edges),
    )
