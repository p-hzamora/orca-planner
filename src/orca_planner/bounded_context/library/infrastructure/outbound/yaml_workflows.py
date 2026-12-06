"""Workflows as YAML: metadata, a Mermaid diagram and the step each node uses."""

import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

import yaml

from orca_planner.bounded_context.library.domain.entities.run import RunRecord
from orca_planner.bounded_context.library.domain.entities.step import StepKind, StepRef
from orca_planner.bounded_context.library.domain.entities.workflow import (
    Edge,
    ParamType,
    Resolve,
    Workflow,
    WorkflowNode,
    WorkflowParam,
    WorkflowStatus,
)
from orca_planner.bounded_context.library.infrastructure.outbound.yaml_steps import (
    Layer,
    YamlVersionedStore,
    dump_yaml,
)
from orca_planner.exceptions.base import PlannerError
from orca_planner.exceptions.library_errors import InvalidBundle, InvalidWorkflow
from orca_planner.shared.mermaid import (
    Report,
    check_branches,
    check_cycles,
    diagram_start,
    parse_flowchart,
)

FIELDS = {"id", "version", "status", "description", "params", "diagram", "nodes"}
NODE_FIELDS = {"uses", "with", "resolve"}


def _scalar(value: object) -> str:
    return str(value).lower() if isinstance(value, bool) else str(value)


def _params(raw: object, report: Report) -> dict[str, WorkflowParam]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        report.add(None, "params must be a map")
        return {}
    params: dict[str, WorkflowParam] = {}
    for name, spec in raw.items():
        if not isinstance(spec, dict) or set(spec) - {"type", "default", "description"}:
            report.add(None, f"param {name!r} must be a map of type, default and description")
            continue
        kind = spec.get("type", "str")
        if kind not in ("bool", "str"):
            report.add(None, f"param {name!r} type must be bool or str")
            continue
        default = spec.get("default")
        params[str(name)] = WorkflowParam(
            type=cast(ParamType, kind),
            default=None if default is None else _scalar(default),
            description=str(spec.get("description") or ""),
        )
    return params


class YamlWorkflowCodec:
    def decode(self, text: str) -> Workflow:
        report = Report()
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as error:
            mark = getattr(error, "problem_mark", None)
            report.add(None, "invalid YAML", mark.line + 1 if mark else None)
            report.raise_if_any(InvalidWorkflow)
        if not isinstance(data, dict):
            report.add(None, "a workflow must be a YAML map")
            report.raise_if_any(InvalidWorkflow)
        if unknown := sorted(str(k) for k in set(data) - FIELDS):
            report.add(None, f"unknown fields {unknown}")
        for key in ("id", "description", "diagram"):
            if not isinstance(data.get(key), str):
                report.add(None, f"{key} must be text")
        version = data.get("version", 1)
        if not isinstance(version, int) or isinstance(version, bool):
            report.add(None, "version must be a whole number")
            version = 1
        status = data.get("status", "draft")
        params = _params(data.get("params"), report)
        raw_nodes = data.get("nodes")
        if not isinstance(raw_nodes, dict):
            report.add(None, "nodes must map each diagram node to the step it uses")
            raw_nodes = {}
        if not isinstance(data.get("diagram"), str):
            report.raise_if_any(InvalidWorkflow)
        graph = parse_flowchart(data["diagram"], diagram_start(text), report)
        check_branches(graph, report)
        check_cycles(graph, report)
        nodes: dict[str, WorkflowNode] = {}
        for key, kind in graph.kinds.items():
            spec = raw_nodes.get(key)
            if spec is None:
                report.add(key, "has no entry in nodes", graph.lines[key])
                continue
            if not isinstance(spec, dict) or set(spec) - NODE_FIELDS or "uses" not in spec:
                report.add(key, "needs a map with uses, and optionally with and resolve")
                continue
            try:
                uses = StepRef.parse(str(spec["uses"]))
            except PlannerError as error:
                report.add(key, error.message, graph.lines[key])
                continue
            given = spec.get("with") or {}
            if not isinstance(given, dict):
                report.add(key, "with must map step parameters to values")
                given = {}
            resolve = None
            if spec.get("resolve") is not None:
                resolve = Resolve.parse(str(spec["resolve"]))
                if resolve is None:
                    report.add(
                        key,
                        "resolve must be 'BRANCH if params.NAME [== VALUE] else BRANCH' or BRANCH",
                    )
            nodes[key] = WorkflowNode(
                key=key,
                kind=cast(StepKind, kind),
                label=graph.labels.get(key, ""),
                uses=uses,
                with_={str(k): _scalar(v) for k, v in given.items()},
                resolve=resolve,
            )
        for key in raw_nodes:
            if key not in graph.kinds:
                report.add(str(key), "is in nodes but not in the diagram")
        report.raise_if_any(InvalidWorkflow)
        return Workflow(
            id=data["id"],
            version=version,
            status=cast(WorkflowStatus, status),
            description=data["description"],
            diagram=data["diagram"],
            nodes=nodes,
            edges=tuple(Edge(s, t, label) for s, t, label, _ in graph.edges),
            params=params,
        )

    def encode(self, workflow: Workflow) -> str:
        document: dict[str, Any] = {
            "id": workflow.id,
            "version": workflow.version,
            "status": workflow.status,
            "description": workflow.description,
        }
        if workflow.params:
            document["params"] = {
                name: {"type": p.type, "default": p.default, "description": p.description}
                for name, p in workflow.params.items()
            }
        document["diagram"] = workflow.diagram.rstrip("\n") + "\n"
        nodes: dict[str, Any] = {}
        for key, node in workflow.nodes.items():
            entry: dict[str, Any] = {"uses": str(node.uses)}
            if node.with_:
                entry["with"] = dict(node.with_)
            if node.resolve is not None:
                entry["resolve"] = str(node.resolve)
            nodes[key] = entry
        document["nodes"] = nodes
        return dump_yaml(document)


def workflow_store(layers: list[Layer]) -> YamlVersionedStore[Workflow]:
    return YamlVersionedStore(layers, "workflows", YamlWorkflowCodec(), InvalidWorkflow)


class PinRegistry:
    """One empty file per pin: `<project>/pins/<workflow>@<version>/<plan-id>`.

    Creating a file is atomic and needs no lock, and pins are only ever added.
    """

    def __init__(self, root: Path) -> None:
        self.root = root / "pins"

    def pinned_by(self, workflow_id: str, version: int) -> tuple[str, ...]:
        folder = self.root / f"{workflow_id}@{version}"
        if not folder.is_dir():
            return ()
        return tuple(sorted(f"plan:{p.name}" for p in folder.iterdir() if p.is_file()))

    def pin(self, workflow_id: str, version: int, plan_id: str) -> None:
        folder = self.root / f"{workflow_id}@{version}"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / plan_id).touch()


class RunRegistry:
    """One JSON file per finished plan: `<project>/runs/<workflow>@<version>/<plan-id>.json`."""

    def __init__(self, root: Path) -> None:
        self.root = root / "runs"

    def record(self, workflow_id: str, version: int, run: RunRecord) -> None:
        folder = self.root / f"{workflow_id}@{version}"
        folder.mkdir(parents=True, exist_ok=True)
        body = json.dumps(asdict(run), indent=2) + "\n"
        fd, temp = tempfile.mkstemp(dir=folder, prefix=".run-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                file.write(body)
            os.replace(temp, folder / f"{run.plan_id}.json")
        finally:
            Path(temp).unlink(missing_ok=True)

    def runs(self, workflow_id: str, version: int) -> tuple[RunRecord, ...]:
        folder = self.root / f"{workflow_id}@{version}"
        if not folder.is_dir():
            return ()
        found: list[RunRecord] = []
        for path in sorted(folder.glob("*.json")):
            try:
                found.append(RunRecord(**json.loads(path.read_text(encoding="utf-8"))))
            except (OSError, ValueError, TypeError) as error:
                raise InvalidWorkflow(f"Cannot read the run record {path}.") from error
        return tuple(found)


BUNDLE_FORMAT = 1


class YamlBundleCodec:
    """`format: 1`, then the step and workflow documents as literal text blocks."""

    def encode(self, steps: list[str], workflows: list[str]) -> str:
        return dump_yaml({"format": BUNDLE_FORMAT, "steps": steps, "workflows": workflows})

    def decode(self, text: str) -> tuple[list[str], list[str]]:
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as error:
            raise InvalidBundle(f"The bundle is not valid YAML: {error}") from error
        if not isinstance(data, dict) or data.get("format") != BUNDLE_FORMAT:
            raise InvalidBundle(f"Not an orca-planner bundle (format {BUNDLE_FORMAT}).")
        found: list[list[str]] = []
        for key in ("steps", "workflows"):
            items = data.get(key, [])
            if not isinstance(items, list) or not all(isinstance(i, str) for i in items):
                raise InvalidBundle(f"The bundle's {key} must be a list of documents.")
            found.append(items)
        return found[0], found[1]
