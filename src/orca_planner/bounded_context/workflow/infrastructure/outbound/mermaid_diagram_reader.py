"""Reads the flowchart text that a dry run prints, with the project's Mermaid grammar."""

from orca_planner.bounded_context.workflow.domain.entities.extracted_diagram import (
    ExtractedDiagram,
    ExtractedEdge,
    ExtractedNode,
    ShapeKind,
)
from orca_planner.exceptions.workflow_errors import InvalidImportDiagram
from orca_planner.shared.mermaid import Report, parse_flowchart

_SHAPES = {
    "task": ShapeKind.TASK,
    "decision": ShapeKind.DECISION,
    "approval": ShapeKind.APPROVAL,
}


class MermaidDiagramReaderAdapter:
    """IDiagramTextReader on shared.mermaid; node ids are the diagram's own keys."""

    def parse(self, text: str) -> ExtractedDiagram:
        report = Report()
        graph = parse_flowchart(text, 1, report, workflows=False)
        if report.errors:
            parts = [
                f"{e['node'] + ': ' if e['node'] else ''}{e['message']}"
                + (f" (line {e['line']})" if e["line"] else "")
                for e in report.errors
            ]
            raise InvalidImportDiagram(
                f"{len(parts)} diagram error(s): " + "; ".join(parts), report.errors
            )
        nodes = tuple(
            ExtractedNode(key, graph.labels.get(key, ""), _SHAPES.get(kind, ShapeKind.UNKNOWN))
            for key, kind in graph.kinds.items()
        )
        edges = tuple(
            ExtractedEdge(source, target, label) for source, target, label, _ in graph.edges
        )
        return ExtractedDiagram(nodes, edges)
