"""Turn what a reader extracted from a diagram into a draft workflow with placeholder steps.

Readers are imperfect, so the factory repairs what the workflow rules would refuse and reports
every repair as a typed warning. Pure domain logic: no parsing of images or text.
"""

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from pathlib import PurePosixPath

from orca_planner.bounded_context.workflow.domain.entities.extracted_diagram import (
    ExtractedDiagram,
    ExtractedEdge,
    ExtractedNode,
    ImportWarning,
    ShapeKind,
    WarningCode,
)
from orca_planner.bounded_context.workflow.domain.entities.step import (
    STEP_ID,
    Step,
    StepKind,
    StepRef,
)
from orca_planner.bounded_context.workflow.domain.entities.workflow import (
    Edge,
    Workflow,
    WorkflowNode,
)
from orca_planner.exceptions.workflow_errors import InvalidWorkflow, NoWorkflowFound
from orca_planner.shared.graph import cyclic, loop_edges

KEY = re.compile(r"[a-z][a-z0-9-]*")
MAX_ID = 64
_MAX_KEY = 48
_OUTCOMES = ("approved", "rejected")
_UNSAFE = re.compile(r"[\[\]{}()|]")
_SHAPES: dict[str, tuple[str, str]] = {
    "task": ("[", "]"),
    "decision": ("{", "}"),
    "approval": ("((", "))"),
}
_KINDS: dict[ShapeKind, StepKind] = {
    ShapeKind.TASK: "task",
    ShapeKind.DECISION: "decision",
    ShapeKind.APPROVAL: "approval",
    ShapeKind.UNKNOWN: "task",
}


@dataclass(frozen=True, slots=True)
class ImportDraft:
    workflow: Workflow
    steps: tuple[Step, ...]
    warnings: tuple[ImportWarning, ...]


def workflow_id_from_name(name: str) -> str:
    """A workflow id from a file name: `Linear Flow.svg` is `linear-flow`."""
    stem = PurePosixPath(name.replace("\\", "/")).stem
    slug = re.sub(r"[^a-z0-9]+", "-", stem.lower()).strip("-")
    if not slug:
        return "imported"
    if not slug[0].isalpha():
        slug = f"imported-{slug}"
    return slug[:MAX_ID].rstrip("-")


def clean_label(text: str, fallback: str) -> str:
    """Whitespace collapsed and the characters Mermaid shapes use removed."""
    cleaned = " ".join(_UNSAFE.sub("", text).split())
    return cleaned or fallback


def _unique(base: str, taken: Collection[str], limit: int = MAX_ID) -> str:
    if base not in taken:
        return base
    number = 2
    while True:
        suffix = f"-{number}"
        candidate = f"{base[: limit - len(suffix)].rstrip('-')}{suffix}"
        if candidate not in taken:
            return candidate
        number += 1


def slug_key(text: str, taken: Collection[str]) -> str:
    """A node key `[a-z][a-z0-9-]*`, unique among `taken` (`-2`, `-3`...); `node-N` when the
    text has nothing to slug."""
    base = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    if not base:
        number = 1
        while f"node-{number}" in taken:
            number += 1
        return f"node-{number}"
    if not base[0].isalpha():
        base = f"node-{base}"
    return _unique(base[:_MAX_KEY].rstrip("-"), taken)


def placeholder_step_id(workflow_id: str, key: str, taken: Collection[str]) -> str:
    """`<workflow>-<key>` cut to 64 characters and made unique."""
    base = f"{workflow_id}-{key}"[:MAX_ID].rstrip("-")
    step_id = _unique(base, taken)
    if STEP_ID.fullmatch(step_id) is None:
        raise InvalidWorkflow(f"Cannot build a step id from {workflow_id!r} and {key!r}.")
    return step_id


def flowchart_text(nodes: Sequence[WorkflowNode], edges: Sequence[Edge]) -> str:
    """The canonical unquoted flowchart: declarations in node order, then edges in edge order."""
    lines = ["flowchart TD"]
    for node in nodes:
        opening, closing = _SHAPES[node.kind]
        lines.append(f"  {node.key}{opening}{clean_label(node.label, node.key)}{closing}")
    for edge in edges:
        arrow = "-->" if edge.label is None else f"-->|{clean_label(edge.label, '')}|"
        lines.append(f"  {edge.source} {arrow} {edge.target}")
    return "\n".join(lines)


def _invalid_id(workflow_id: str) -> InvalidWorkflow:
    message = f"id {workflow_id!r} must match [a-z][a-z0-9-]* (at most 64 characters)"
    return InvalidWorkflow(
        f"Workflow id {workflow_id!r} is invalid: {message}",
        {"errors": [{"node": None, "line": None, "message": message}]},
    )


class _Draft:
    """One run of the repair rules R1 to R10."""

    def __init__(self, diagram: ExtractedDiagram, source_name: str, keep_ids: bool) -> None:
        self.diagram = diagram
        self.source_name = source_name
        self.keep_ids = keep_ids
        self.warnings: list[ImportWarning] = list(diagram.warnings)
        self.keys: dict[str, str] = {}
        self.kinds: dict[str, StepKind] = {}
        self.edges: list[Edge] = []
        self.labels: dict[str, str] = {}

    def warn(self, code: WarningCode, node: str | None, message: str) -> None:
        self.warnings.append(ImportWarning(code, node, message))

    def run(self) -> None:
        terminals = {n.id for n in self.diagram.nodes if n.shape is ShapeKind.TERMINAL}
        nodes: dict[str, ExtractedNode] = {}
        for node in self.diagram.nodes:
            if node.shape is not ShapeKind.TERMINAL and node.id not in terminals:
                nodes.setdefault(node.id, node)
        if not nodes:
            raise NoWorkflowFound(self.source_name, [w.message for w in self.warnings])
        self._name_nodes(list(nodes.values()))
        self.edges = self._clean_edges(terminals)

    def _name_nodes(self, nodes: list[ExtractedNode]) -> None:
        taken: set[str] = set()
        if self.keep_ids:  # a kept id is reserved first so a slug never takes it
            for node in nodes:
                if KEY.fullmatch(node.id) and node.id not in taken:
                    self.keys[node.id] = node.id
                    taken.add(node.id)
        for node in nodes:
            if node.id not in self.keys:
                key = slug_key(node.label if node.label.strip() else node.id, taken)
                self.keys[node.id] = key
                taken.add(key)
        for node in nodes:
            key = self.keys[node.id]
            self.kinds[key] = _KINDS[node.shape]
            if node.shape is ShapeKind.UNKNOWN:
                self.warn(
                    WarningCode.UNKNOWN_SHAPE,
                    key,
                    f"{key} has a shape that is not recognised; kept as a task.",
                )
            cleaned = clean_label(node.label, "")
            if not cleaned:
                self.labels[key] = key
                self.warn(WarningCode.LABEL_MISSING, key, f"{key} has no label; its key is used.")
                continue
            self.labels[key] = cleaned
            if cleaned != " ".join(node.label.split()):
                self.warn(
                    WarningCode.LABEL_ADJUSTED,
                    key,
                    f"The label of {key} had characters removed: {cleaned!r}.",
                )

    def _clean_edges(self, terminals: set[str]) -> list[Edge]:
        outgoing = self._usable_edges(terminals)
        repaired: dict[tuple[str, str], Edge] = {}
        for source, edges in outgoing.items():
            for edge in self._repair_labels(source, edges):
                repaired[(edge.source, edge.target)] = edge
        # Keep the order the reader found them in, dropping those that would close a cycle.
        accepted: list[Edge] = []
        done: set[tuple[str, str]] = set()
        for found in self.diagram.edges:
            pair = (self.keys.get(found.source, ""), self.keys.get(found.target, ""))
            kept = repaired.get(pair)
            if kept is None or pair in done:
                continue
            done.add(pair)
            edge = kept
            if self._acyclic([*accepted, edge]):
                accepted.append(edge)
            else:
                self.warn(
                    WarningCode.EDGE_DROPPED,
                    edge.source,
                    f"Dropped the edge {edge.source} -> {edge.target}: it closes a cycle.",
                )
        return accepted

    def _usable_edges(self, terminals: set[str]) -> dict[str, list[ExtractedEdge]]:
        """Edges between kept nodes, once each; dangling, self and duplicate edges are dropped."""
        outgoing: dict[str, list[ExtractedEdge]] = {}
        seen: set[tuple[str, str]] = set()
        for edge in self.diagram.edges:
            if edge.source in terminals or edge.target in terminals:
                continue
            source, target = self.keys.get(edge.source), self.keys.get(edge.target)
            if source is None or target is None:
                reason = "an end of it is not a node"
            elif source == target:
                reason = "it points at its own node"
            elif (source, target) in seen:
                reason = "the same two nodes are already joined"
            else:
                seen.add((source, target))
                outgoing.setdefault(source, []).append(edge)
                continue
            self.warn(
                WarningCode.EDGE_DROPPED,
                source,
                f"Dropped the edge {edge.source} -> {edge.target}: {reason}.",
            )
        return outgoing

    def _repair_labels(self, source: str, edges: list[ExtractedEdge]) -> list[Edge]:
        kind = self.kinds[source]
        pairs = [(self.keys[e.target], self._edge_label(source, e)) for e in edges]
        if kind == "decision" and len(pairs) < 2:
            self.kinds[source] = "task"
            self.warn(
                WarningCode.DECISION_DEMOTED,
                source,
                f"{source} has fewer than two branches; kept as a task.",
            )
            return [Edge(source, target) for target, _ in pairs]
        if kind == "task":
            for target, label in pairs:
                if label is not None:
                    self.warn(
                        WarningCode.BRANCH_LABEL_DROPPED,
                        source,
                        f"Dropped the label {label!r} on {source} -> {target}: a task has "
                        "no branches.",
                    )
            return [Edge(source, target) for target, _ in pairs]
        if kind == "approval":
            return [
                Edge(source, target, self._outcome(source, target, label))
                for target, label in pairs
            ]
        return self._decision_branches(source, pairs)

    def _edge_label(self, source: str, edge: ExtractedEdge) -> str | None:
        if edge.label is None:
            return None
        cleaned = clean_label(edge.label, "")
        if cleaned and cleaned != " ".join(edge.label.split()):
            self.warn(
                WarningCode.LABEL_ADJUSTED,
                source,
                f"The branch label of {source} -> {self.keys[edge.target]} had characters "
                f"removed: {cleaned!r}.",
            )
        return cleaned or None

    def _outcome(self, source: str, target: str, label: str | None) -> str | None:
        if label is None:
            return None
        for outcome in _OUTCOMES:
            if label.lower() == outcome:
                return outcome
        self.warn(
            WarningCode.BRANCH_LABEL_DROPPED,
            source,
            f"Dropped the label {label!r} on {source} -> {target}: an approval's branches are "
            "approved or rejected.",
        )
        return None

    def _decision_branches(self, source: str, pairs: list[tuple[str, str | None]]) -> list[Edge]:
        used = {label for _, label in pairs if label is not None}
        seen: set[str] = set()
        counter = 0
        found: list[Edge] = []
        for target, label in pairs:
            if label is None:
                counter += 1
                while f"branch-{counter}" in used:
                    counter += 1
                label = f"branch-{counter}"
                used.add(label)
                self.warn(
                    WarningCode.UNLABELLED_BRANCH,
                    source,
                    f"The branch {source} -> {target} had no label; named {label!r}.",
                )
            elif label in seen:
                renamed = _unique(label, used, limit=10_000)
                used.add(renamed)
                self.warn(
                    WarningCode.DUPLICATE_BRANCH_LABEL,
                    source,
                    f"The label {label!r} of {source} was used twice; {target} is now {renamed!r}.",
                )
                label = renamed
            seen.add(label)
            found.append(Edge(source, target, label))
        return found

    def _acyclic(self, edges: Sequence[Edge]) -> bool:
        """Only a labelled branch of a decision or approval may go back to an earlier node."""
        keys = list(self.labels)
        loops = loop_edges(
            keys,
            (
                (e.source, e.target, e.label is not None and self.kinds[e.source] != "task")
                for e in edges
            ),
        )
        return not cyclic(
            keys, [(e.source, e.target) for e in edges if (e.source, e.target) not in loops]
        )


def draft_workflow(
    diagram: ExtractedDiagram, workflow_id: str, source_name: str, *, keep_ids: bool = False
) -> ImportDraft:
    """A draft workflow, version 1, with one placeholder step per node.

    `keep_ids` keeps node ids that already are valid keys (a diagram printed by a dry run);
    otherwise keys are slugged from the labels.
    Raises NoWorkflowFound when nothing is left after dropping start and end markers, and
    InvalidWorkflow when `workflow_id` is not a valid id.
    """
    if STEP_ID.fullmatch(workflow_id) is None:
        raise _invalid_id(workflow_id)
    draft = _Draft(diagram, source_name, keep_ids)
    draft.run()
    nodes: dict[str, WorkflowNode] = {}
    steps: list[Step] = []
    step_ids: set[str] = set()
    for key, kind in draft.kinds.items():
        step_id = placeholder_step_id(workflow_id, key, step_ids)
        step_ids.add(step_id)
        label = draft.labels[key]
        steps.append(Step(id=step_id, version=1, kind=kind, description=label, prompt=""))
        nodes[key] = WorkflowNode(key=key, kind=kind, label=label, uses=StepRef(step_id, 1))
    workflow = Workflow(
        id=workflow_id,
        version=1,
        status="draft",
        description=f"Imported from {source_name.strip() or 'an image'}",
        diagram=flowchart_text(list(nodes.values()), draft.edges),
        nodes=nodes,
        edges=tuple(draft.edges),
    )
    return ImportDraft(workflow, tuple(steps), tuple(draft.warnings))
