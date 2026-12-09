"""Yaml-free drawing primitives: a tree of nodes and groups rendered as a Mermaid flowchart.

Groups are workflow nodes. A collapsed group is drawn as one `[["..."]]` node; an expanded
group is a subgraph holding its children. Edges are drawn between the visible representatives.
"""

from collections.abc import Iterable, Sequence
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from typing import Literal

NodeKind = Literal["task", "decision", "approval"]


@dataclass(frozen=True, slots=True)
class DrawNode:
    id: str
    kind: NodeKind
    text: tuple[str, ...]
    parent: str | None = None


@dataclass(frozen=True, slots=True)
class DrawGroup:
    id: str
    title: str
    text: tuple[str, ...]
    parent: str | None = None


@dataclass(frozen=True, slots=True)
class DrawEdge:
    source: str
    target: str
    label: str | None = None


@dataclass(frozen=True, slots=True)
class Drawing:
    direction: str
    nodes: tuple[DrawNode, ...]
    groups: tuple[DrawGroup, ...]
    edges: tuple[DrawEdge, ...]


def group_paths(drawing: Drawing) -> tuple[str, ...]:
    """Every expandable path, parents before children, in drawing order."""
    children: dict[str | None, list[str]] = {}
    for group in drawing.groups:
        children.setdefault(group.parent, []).append(group.id)
    ordered: list[str] = []

    def visit(parent: str | None) -> None:
        for path in children.get(parent, ()):
            ordered.append(path)
            visit(path)

    visit(None)
    known = set(ordered)
    ordered.extend(g.id for g in drawing.groups if g.id not in known)
    return tuple(ordered)


def normalize_expand(requested: Iterable[str], drawing: Drawing) -> frozenset[str]:
    """'all' -> every group path; a nested path also opens its parents. Unknown paths are ignored."""
    parents = {g.id: g.parent for g in drawing.groups}
    opened: set[str] = set()
    for path in requested:
        if path == "all":
            return frozenset(parents)
        current = path if path in parents else None
        while current is not None and current not in opened:
            opened.add(current)
            current = parents[current]
    return frozenset(opened)


def mermaid_ids(ids: Sequence[str]) -> dict[str, str]:
    """Mermaid-safe IDs: plain IDs keep themselves, dotted paths become `a__b` (then `_2`...)."""
    result = {i: i for i in ids if "." not in i}
    used = set(result.values())
    for path in ids:
        if "." not in path:
            continue
        candidate = base = path.replace(".", "__")
        count = 2
        while candidate in used:
            candidate = f"{base}_{count}"
            count += 1
        used.add(candidate)
        result[path] = candidate
    return result


def _text(lines: Sequence[str]) -> str:
    return "<br/>".join(lines).replace('"', "'")


def render(drawing: Drawing, expand: AbstractSet[str]) -> str:
    groups = {g.id: g for g in drawing.groups}
    ids = mermaid_ids([*(n.id for n in drawing.nodes), *groups])

    def collapsed(path: str) -> bool:
        current: str | None = path
        while current is not None:
            if current not in expand:
                return True
            current = groups[current].parent
        return False

    def rep(item: str) -> str:
        parent = (
            groups[item].parent
            if item in groups
            else next((n.parent for n in drawing.nodes if n.id == item), None)
        )
        outer = item
        current = item if item in groups else parent
        while current is not None:
            if collapsed(current):
                outer = current
            current = groups[current].parent
        return outer

    lines = [f"flowchart {drawing.direction}"]

    def emit(parent: str | None, depth: int) -> None:
        pad = "  " * depth
        for node in drawing.nodes:
            if node.parent != parent:
                continue
            text = _text(node.text)
            shape = {
                "task": f'["{text}"]',
                "decision": f'{{"{text}"}}',
                "approval": f'(("{text}"))',
            }[node.kind]
            lines.append(f"{pad}{ids[node.id]}{shape}")
        for group in drawing.groups:
            if group.parent != parent:
                continue
            if collapsed(group.id):
                lines.append(f'{pad}{ids[group.id]}[["{_text(group.text)}"]]')
            else:
                lines.append(f'{pad}subgraph {ids[group.id]} ["{_text((group.title,))}"]')
                emit(group.id, depth + 1)
                lines.append(f"{pad}end")

    emit(None, 1)
    seen: set[tuple[str, str, str | None]] = set()
    for edge in drawing.edges:
        source, target = rep(edge.source), rep(edge.target)
        key = (source, target, edge.label)
        if source == target or key in seen:
            continue
        seen.add(key)
        arrow = f"-->|{edge.label}|" if edge.label else "-->"
        lines.append(f"  {ids[source]} {arrow} {ids[target]}")
    return "\n".join(lines)
