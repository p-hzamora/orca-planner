"""The Mermaid flowchart subset that workflows and harnesses are drawn in.

Shapes give node kinds: `[task]`, `{decision}` and `((approval))`. Edges may carry a branch
label, `-->|label|`: decisions name every branch; in workflows an approval may label its
edges `approved` or `rejected`, and a labelled branch may loop back to an earlier node.
Syntax lives only here.
"""

import re
from dataclasses import dataclass, field
from typing import Any

import yaml

from orca_planner.exceptions.base import PlannerError
from orca_planner.shared.graph import cyclic, loop_edges

NODE_ID = re.compile(r"[a-z][a-z0-9_-]*")
_HEADER = re.compile(r"flowchart\s+(TD|LR)")
_NODE = re.compile(r"\s*([A-Za-z][\w-]*)(\[\[[^\]]*\]\]|\(\([^()]*\)\)|\[[^\]]*\]|\{[^}]*\})?")
_ARROW = re.compile(r"\s*-->\s*(?:\|([^|]*)\|)?")
_KINDS = {"[": "task", "{": "decision", "(": "approval"}
_WORKFLOW_ONLY = "workflow nodes ([[...]]) are only allowed in workflows"


@dataclass
class Report:
    errors: list[dict[str, Any]] = field(default_factory=list)

    def add(self, node: str | None, message: str, line: int | None = None) -> None:
        self.errors.append({"node": node, "line": line, "message": message})

    def raise_if_any(self, error: type[PlannerError]) -> None:
        if self.errors:
            parts = [
                f"{e['node'] + ': ' if e['node'] else ''}{e['message']}"
                + (f" (line {e['line']})" if e["line"] else "")
                for e in self.errors
            ]
            raise error(
                f"{len(parts)} diagram error(s): " + "; ".join(parts), {"errors": self.errors}
            )


@dataclass
class Graph:
    kinds: dict[str, str] = field(default_factory=dict)
    lines: dict[str, int] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)
    # (source, target, label, line), in order of appearance.
    edges: list[tuple[str, str, str | None, int]] = field(default_factory=list)


def diagram_start(text: str) -> int:
    """File line (1-based) of the first line of the diagram value."""
    try:
        root = yaml.compose(text)
    except yaml.YAMLError:
        return 1
    if isinstance(root, yaml.MappingNode):
        for key, value in root.value:
            if getattr(key, "value", None) == "diagram" and isinstance(value, yaml.ScalarNode):
                return value.start_mark.line + (2 if value.style in ("|", ">") else 1)
    return 1


def statement(
    line: str, graph: Graph, number: int, report: Report, *, workflows: bool = False
) -> None:
    position, previous, label = 0, None, None
    while True:
        match = _NODE.match(line, position)
        if match is None:
            return report.add(None, f"unsupported statement {line.strip()!r}", number)
        key, shape = match.group(1), match.group(2)
        if shape:
            double = shape.startswith(("((", "[["))
            kind = "workflow" if shape.startswith("[[") else _KINDS[shape[0]]
            inner = shape[2:-2] if double else shape[1:-1]
            if kind == "workflow" and not workflows and key not in graph.kinds:
                report.add(key, _WORKFLOW_ONLY, number)
            graph.labels.setdefault(key, inner.strip())
            if graph.kinds.setdefault(key, kind) != kind:
                report.add(key, "is drawn with two different shapes", number)
        elif key not in graph.kinds:
            return report.add(key, "is used before it has a shape", number)
        graph.lines.setdefault(key, number)
        if previous is not None:
            graph.edges.append((previous, key, label, number))
        position = match.end()
        arrow = _ARROW.match(line, position)
        if arrow is None:
            if line[position:].strip():
                report.add(None, f"unsupported statement {line.strip()!r}", number)
            return
        previous, label = key, (arrow.group(1) or "").strip() or None
        if arrow.group(1) is not None and label is None:
            report.add(key, "has an empty branch label", number)
        position = arrow.end()


def parse_flowchart(diagram: str, offset: int, report: Report, *, workflows: bool = False) -> Graph:
    graph = Graph()
    header = False
    for index, raw in enumerate(diagram.splitlines()):
        line, number = raw.rstrip(), offset + index
        if not line.strip():
            continue
        if not header:
            header = True
            if not _HEADER.fullmatch(line.strip()):
                report.add(None, "only 'flowchart TD' or 'flowchart LR' is supported", number)
            continue
        statement(line, graph, number, report, workflows=workflows)
    if not graph.kinds:
        report.add(None, "the diagram has no nodes")
    return graph


def check_cycles(graph: Graph, report: Report, *, loops: bool = False) -> None:
    """Refuse cycles; with `loops`, a labelled branch of a decision or approval may go back."""
    if loops:
        back = loop_edges(
            graph.kinds,
            (
                (s, t, lb is not None and graph.kinds.get(s) != "task")
                for s, t, lb, _ in graph.edges
            ),
        )
        rest = [(s, t) for s, t, _, _ in graph.edges if (s, t) not in back]
        for key in sorted(cyclic(graph.kinds, rest), key=list(graph.kinds).index):
            report.add(
                key,
                "is part of a dependency cycle; only a labelled branch of a decision or "
                "approval can loop back",
                graph.lines[key],
            )
        return
    successors: dict[str, set[str]] = {key: set() for key in graph.kinds}
    for source, target, _, _ in graph.edges:
        successors[source].add(target)
    for key in graph.kinds:
        seen: set[str] = set()
        stack = list(successors[key])
        while stack:
            node = stack.pop()
            if node not in seen:
                seen.add(node)
                stack.extend(successors[node])
        if key in seen:
            report.add(key, "is part of a dependency cycle", graph.lines[key])


def check_branches(
    graph: Graph, report: Report, *, outcomes: bool = False
) -> dict[str, dict[str, list[str]]]:
    """Branch labels by decision. With `outcomes`, approvals may label edges approved or
    rejected (an unlabelled approval edge counts as approved)."""
    outgoing: dict[str, list[tuple[str, str | None, int]]] = {k: [] for k in graph.kinds}
    for source, target, label, number in graph.edges:
        outgoing[source].append((target, label, number))
    branches: dict[str, dict[str, list[str]]] = {}
    for key, kind in graph.kinds.items():
        if not NODE_ID.fullmatch(key):
            report.add(key, "id must match [a-z][a-z0-9_-]*", graph.lines[key])
        edges = outgoing[key]
        if kind == "approval" and outcomes:
            for _, label, number in edges:
                if label not in (None, "approved", "rejected"):
                    report.add(
                        key, f"an approval's edges are approved or rejected, not {label!r}", number
                    )
            continue
        if kind != "decision":
            if any(label for _, label, _ in edges):
                report.add(key, f"a {kind} node cannot have labelled branches", graph.lines[key])
            continue
        found: dict[str, list[str]] = {}
        for target, label, number in edges:
            if label is None:
                report.add(key, f"missing branch label on the edge to {target}", number)
            elif label in found and target in found[label]:
                continue
            elif label in found:
                report.add(key, f"duplicate branch label {label!r}", number)
            else:
                found[label] = []
            if label is not None:
                found[label].append(target)
        if len(found) < 2:
            report.add(key, "a decision needs at least two branches", graph.lines[key])
        branches[key] = found
    return branches
