"""Reads the YAML harness with a Mermaid flowchart subset. Syntax lives only here."""

import re
from dataclasses import dataclass, field
from typing import Any

import yaml
from pydantic import ValidationError

from orca_planner.bounded_context.planning.application.dtos.harness_dto import HarnessDto, NodeDto
from orca_planner.bounded_context.planning.application.dtos.task_dto import DefinitionDto
from orca_planner.exceptions.planning_errors import InvalidDiagram

_ID = re.compile(r"[a-z][a-z0-9_-]*")
_HEADER = re.compile(r"flowchart\s+(TD|LR)")
_NODE = re.compile(r"\s*([A-Za-z][\w-]*)(\(\([^()]*\)\)|\[[^\]]*\]|\{[^}]*\})?")
_ARROW = re.compile(r"\s*-->\s*(?:\|([^|]*)\|)?")
_KINDS = {"[": "task", "{": "decision", "(": "approval"}


@dataclass
class _Report:
    errors: list[dict[str, Any]] = field(default_factory=list)

    def add(self, node: str | None, message: str, line: int | None = None) -> None:
        self.errors.append({"node": node, "line": line, "message": message})

    def raise_if_any(self) -> None:
        if self.errors:
            parts = [
                f"{e['node'] + ': ' if e['node'] else ''}{e['message']}"
                + (f" (line {e['line']})" if e["line"] else "")
                for e in self.errors
            ]
            raise InvalidDiagram(
                f"{len(parts)} diagram error(s): " + "; ".join(parts), {"errors": self.errors}
            )


@dataclass
class _Graph:
    kinds: dict[str, str] = field(default_factory=dict)
    lines: dict[str, int] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)
    # (source, target, label, line), in order of appearance.
    edges: list[tuple[str, str, str | None, int]] = field(default_factory=list)


def _diagram_start(text: str) -> int:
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


def _statement(line: str, graph: _Graph, number: int, report: _Report) -> None:
    position, previous, label = 0, None, None
    while True:
        match = _NODE.match(line, position)
        if match is None:
            return report.add(None, f"unsupported statement {line.strip()!r}", number)
        key, shape = match.group(1), match.group(2)
        if shape:
            kind = _KINDS[shape[0]]
            inner = shape[2:-2] if shape.startswith("((") else shape[1:-1]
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


def _parse_diagram(diagram: str, offset: int, report: _Report) -> _Graph:
    graph = _Graph()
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
        _statement(line, graph, number, report)
    if not graph.kinds:
        report.add(None, "the diagram has no nodes")
    return graph


def _check_cycles(graph: _Graph, report: _Report) -> None:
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


def _check_nodes(graph: _Graph, report: _Report) -> dict[str, dict[str, list[str]]]:
    outgoing: dict[str, list[tuple[str, str | None, int]]] = {k: [] for k in graph.kinds}
    for source, target, label, number in graph.edges:
        outgoing[source].append((target, label, number))
    branches: dict[str, dict[str, list[str]]] = {}
    for key, kind in graph.kinds.items():
        if not _ID.fullmatch(key):
            report.add(key, "id must match [a-z][a-z0-9_-]*", graph.lines[key])
        edges = outgoing[key]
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


def _definitions(
    graph: _Graph, tasks: object, requires: dict[str, list[str]], report: _Report
) -> dict[str, DefinitionDto]:
    if not isinstance(tasks, dict):
        report.add(None, "'tasks' must be a map of node id to task details")
        tasks = {}
    definitions: dict[str, DefinitionDto] = {}
    for key, kind in graph.kinds.items():
        if kind == "task" and key not in tasks:
            report.add(key, "task node has no entry in 'tasks'", graph.lines[key])
    for key, details in tasks.items():
        if graph.kinds.get(key) != "task":
            report.add(str(key), "has task details but no task node in the diagram")
        elif not isinstance(details, dict) or {"id", "requires"} & details.keys():
            report.add(key, "details must be a map without 'id' or 'requires'", graph.lines[key])
        else:
            try:
                definitions[key] = DefinitionDto(id=key, requires=tuple(requires[key]), **details)
            except ValidationError as error:
                fields = sorted({str(e["loc"][0]) if e["loc"] else "?" for e in error.errors()})
                report.add(key, f"invalid task details: {fields}", graph.lines[key])
    return definitions


class HarnessParser:
    def parse(self, text: str) -> HarnessDto:
        report = _Report()
        try:
            document = yaml.safe_load(text)
        except yaml.YAMLError as error:
            mark = getattr(error, "problem_mark", None)
            report.add(None, "invalid YAML", mark.line + 1 if mark else None)
            report.raise_if_any()
        if not isinstance(document, dict) or document.get("version") != 1:
            report.add(None, "the harness must be a map with 'version: 1'")
        if not isinstance(document, dict) or not isinstance(document.get("diagram"), str):
            report.add(None, "'diagram' must be a Mermaid flowchart string")
            report.raise_if_any()
        assert isinstance(document, dict)
        graph = _parse_diagram(document["diagram"], _diagram_start(text), report)
        requires: dict[str, list[str]] = {key: [] for key in graph.kinds}
        for source, target, _, _ in graph.edges:
            if source in requires and target in requires and source not in requires[target]:
                requires[target].append(source)
        branches = _check_nodes(graph, report)
        _check_cycles(graph, report)
        definitions = _definitions(graph, document.get("tasks", {}), requires, report)
        report.raise_if_any()
        return HarnessDto(
            nodes={
                key: NodeDto(
                    kind=kind,  # type: ignore[arg-type]
                    requires=tuple(requires[key]),
                    label=graph.labels.get(key, ""),
                    branches={k: tuple(v) for k, v in branches.get(key, {}).items()},
                )
                for key, kind in graph.kinds.items()
            },
            tasks=definitions,
        )
