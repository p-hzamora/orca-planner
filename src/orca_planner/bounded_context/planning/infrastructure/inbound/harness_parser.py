"""Reads the YAML harness. The diagram syntax lives in orca_planner.shared.mermaid."""

import yaml
from pydantic import ValidationError

from orca_planner.bounded_context.planning.application.dtos.harness_dto import HarnessDto, NodeDto
from orca_planner.bounded_context.planning.application.dtos.task_dto import DefinitionDto
from orca_planner.exceptions.planning_errors import InvalidDiagram
from orca_planner.shared.mermaid import (
    Graph,
    Report,
    check_branches,
    check_cycles,
    diagram_start,
    parse_flowchart,
)


def _definitions(
    graph: Graph, tasks: object, requires: dict[str, list[str]], report: Report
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
        report = Report()
        try:
            document = yaml.safe_load(text)
        except yaml.YAMLError as error:
            mark = getattr(error, "problem_mark", None)
            report.add(None, "invalid YAML", mark.line + 1 if mark else None)
            report.raise_if_any(InvalidDiagram)
        if not isinstance(document, dict) or document.get("version") != 1:
            report.add(None, "the harness must be a map with 'version: 1'")
        if not isinstance(document, dict) or not isinstance(document.get("diagram"), str):
            report.add(None, "'diagram' must be a Mermaid flowchart string")
            report.raise_if_any(InvalidDiagram)
        assert isinstance(document, dict)
        graph = parse_flowchart(document["diagram"], diagram_start(text), report)
        requires: dict[str, list[str]] = {key: [] for key in graph.kinds}
        for source, target, _, _ in graph.edges:
            if source in requires and target in requires and source not in requires[target]:
                requires[target].append(source)
        branches = check_branches(graph, report)
        check_cycles(graph, report)
        definitions = _definitions(graph, document.get("tasks", {}), requires, report)
        report.raise_if_any(InvalidDiagram)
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
