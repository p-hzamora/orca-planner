"""Workflows as YAML: metadata, a Mermaid diagram and the step each node uses."""

import hashlib
import json
import os
import shutil
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any, cast

import yaml

from orca_planner.bounded_context.workflow.domain.entities.run import RunRecord
from orca_planner.bounded_context.workflow.domain.entities.step import parse_uses
from orca_planner.bounded_context.workflow.domain.entities.workflow import (
    Edge,
    NodeKind,
    ParamType,
    Resolve,
    Workflow,
    WorkflowNode,
    WorkflowParam,
    WorkflowStatus,
)
from orca_planner.bounded_context.workflow.infrastructure.outbound.yaml_steps import (
    Layer,
    YamlVersionedStore,
    dump_yaml,
    encode_worker,
    read_worker,
    version_file,
)
from orca_planner.exceptions.base import PlannerError
from orca_planner.exceptions.workflow_errors import InvalidBundle, InvalidWorkflow
from orca_planner.shared.mermaid import (
    Report,
    check_branches,
    check_cycles,
    diagram_start,
    parse_flowchart,
)

FIELDS = {
    "id",
    "version",
    "status",
    "description",
    "params",
    "inputs",
    "outputs",
    "diagram",
    "nodes",
}
NODE_FIELDS = {
    "uses",
    "with",
    "resolve",
    "by",
    "when",
    "max_loops",
    "outputs",
    "worker",
    "variant",
}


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
        if not isinstance(spec, dict) or set(spec) - {"type", "default", "description", "values"}:
            report.add(
                None, f"param {name!r} must be a map of type, default, description and values"
            )
            continue
        kind = spec.get("type", "str")
        if kind not in ("bool", "str"):
            report.add(None, f"param {name!r} type must be bool or str")
            continue
        default = spec.get("default")
        values = spec.get("values")
        if values is not None and (
            not isinstance(values, list) or not all(isinstance(v, str) for v in values)
        ):
            report.add(None, f"param {name!r} values must be a list of text")
            values = None
        params[str(name)] = WorkflowParam(
            type=cast(ParamType, kind),
            default=None if default is None else _scalar(default),
            description=str(spec.get("description") or ""),
            values=tuple(values or ()),
        )
    return params


def _names(raw: object, key: str, report: Report) -> tuple[str, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
        report.add(None, f"{key} must be a list of names")
        return ()
    return tuple(raw)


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
        inputs = _names(data.get("inputs"), "inputs", report)
        outputs = _names(data.get("outputs"), "outputs", report)
        raw_nodes = data.get("nodes")
        if not isinstance(raw_nodes, dict):
            report.add(None, "nodes must map each diagram node to the step it uses")
            raw_nodes = {}
        if not isinstance(data.get("diagram"), str):
            report.raise_if_any(InvalidWorkflow)
        graph = parse_flowchart(data["diagram"], diagram_start(text), report, workflows=True)
        check_branches(graph, report, outcomes=True)
        check_cycles(graph, report, loops=True)
        nodes: dict[str, WorkflowNode] = {}
        for key, kind in graph.kinds.items():
            spec = raw_nodes.get(key)
            if spec is None:
                report.add(key, "has no entry in nodes", graph.lines[key])
                continue
            if not isinstance(spec, dict) or set(spec) - NODE_FIELDS or "uses" not in spec:
                report.add(
                    key,
                    "needs a map with uses, and optionally with, resolve, by, worker, when, max_loops and outputs",
                )
                continue
            try:
                use_kind, uses = parse_uses(str(spec["uses"]))
            except PlannerError as error:
                report.add(key, error.message, graph.lines[key])
                continue
            if kind == "workflow" and use_kind == "role":
                report.add(
                    key, "is drawn [[...]] but uses a role; use workflow:ID@V", graph.lines[key]
                )
                continue
            if kind == "workflow" and use_kind != "workflow":
                report.add(
                    key,
                    "is drawn [[...]] but uses a step; use workflow:ID@V",
                    graph.lines[key],
                )
                continue
            if kind != "workflow" and use_kind == "workflow":
                report.add(key, "uses a workflow, so draw it [[Label]]", graph.lines[key])
                continue
            renames = spec.get("outputs") or {}
            if not isinstance(renames, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in renames.items()
            ):
                report.add(key, "outputs must map output names to names")
                renames = {}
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
            decider = spec.get("by")
            if decider is not None and decider not in ("person", "agent"):
                report.add(key, "by must be person or agent")
                decider = None
            worker_problems: list[str] = []
            worker = read_worker(spec.get("worker"), worker_problems)
            for message in worker_problems:
                report.add(key, message)
            when = spec.get("when") or {}
            if not isinstance(when, dict) or not all(isinstance(v, str) for v in when.values()):
                report.add(key, "when must map branch labels to text")
                when = {}
            max_loops = spec.get("max_loops")
            if max_loops is not None and (
                not isinstance(max_loops, int) or isinstance(max_loops, bool)
            ):
                report.add(key, "max_loops must be a whole number")
                max_loops = None
            variant = spec.get("variant")
            if variant is not None and not isinstance(variant, str):
                report.add(key, "variant must be text")
                variant = None
            nodes[key] = WorkflowNode(
                key=key,
                kind=cast(NodeKind, kind),
                label=graph.labels.get(key, ""),
                uses=uses,
                with_={str(k): _scalar(v) for k, v in given.items()},
                resolve=resolve,
                decider=decider,
                when={str(k): v for k, v in when.items()},
                max_loops=max_loops,
                outputs=dict(renames),
                worker=worker,
                variant=variant,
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
            inputs=inputs,
            outputs=outputs,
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
                | ({"values": list(p.values)} if p.values else {})
                for name, p in workflow.params.items()
            }
        if workflow.inputs:
            document["inputs"] = list(workflow.inputs)
        if workflow.outputs:
            document["outputs"] = list(workflow.outputs)
        document["diagram"] = workflow.diagram.rstrip("\n") + "\n"
        nodes: dict[str, Any] = {}
        for key, node in workflow.nodes.items():
            entry: dict[str, Any] = {"uses": node.reference}
            if node.variant is not None:
                entry["variant"] = node.variant
            if node.with_:
                entry["with"] = dict(node.with_)
            if node.outputs:
                entry["outputs"] = dict(node.outputs)
            if node.resolve is not None:
                entry["resolve"] = str(node.resolve)
            if node.decider is not None:
                entry["by"] = node.decider
            if node.worker is not None:
                entry["worker"] = encode_worker(node.worker)
            if node.when:
                entry["when"] = dict(node.when)
            if node.max_loops is not None:
                entry["max_loops"] = node.max_loops
            nodes[key] = entry
        document["nodes"] = nodes
        return dump_yaml(document)


def workflow_store(layers: list[Layer]) -> YamlVersionedStore[Workflow]:
    return YamlVersionedStore(layers, "workflows", YamlWorkflowCodec(), InvalidWorkflow)


class _LayeredRecords:
    """Where pins and run records of a workflow version live.

    They go to the root of the writable layer that holds the version, so a workflow in the
    user workflow store (`~/.orca-planner`) keeps one record set that every project sees. Anything
    else is recorded in the project. Reads merge every writable
    root. A record in a shared root is tagged with the project that wrote it, so plans with
    the same ID in different projects do not collide.
    """

    def __init__(self, layers: list[Layer], folder: str, suffix: str = "") -> None:
        self.suffix = suffix
        self.layers = [layer for layer in layers if layer.writable]
        self.project = self.layers[0].root
        self.folder = folder
        self.origin = str(self.project.resolve())
        self.tag = hashlib.sha1(self.origin.encode()).hexdigest()[:8]

    def owner(self, workflow_id: str, version: int) -> Path:
        for layer in self.layers:
            if version_file(layer.root / "workflows", workflow_id, version).is_file():
                return layer.root
        return self.project

    def name(self, root: Path, plan_id: str) -> str:
        return plan_id if root == self.project else f"{plan_id}~{self.tag}"

    def folders(self, workflow_id: str, version: int) -> list[tuple[Path, Path]]:
        roots = list(dict.fromkeys(layer.root for layer in self.layers))
        found = ((root, root / self.folder / f"{workflow_id}@{version}") for root in roots)
        return [(root, folder) for root, folder in found if folder.is_dir()]

    def forget(self, workflow_id: str, version: int) -> None:
        for _, folder in self.folders(workflow_id, version):
            shutil.rmtree(folder, ignore_errors=True)

    def record_files(self, workflow_id: str, version: int, plan_id: str) -> list[Path]:
        """This plan's record in each root: the exact name, never a glob or a prefix scan."""
        files = (
            folder / (self.name(root, plan_id) + self.suffix)
            for root, folder in self.folders(workflow_id, version)
        )
        return [path for path in files if path.is_file()]

    def holds(self, workflow_id: str, version: int, plan_id: str) -> int:
        return len(self.record_files(workflow_id, version, plan_id))

    def release(self, workflow_id: str, version: int, plan_id: str) -> int:
        """Remove this plan's records; returns the ones that existed.

        Empty folders stay: `pin` recreates them, and removing one could race a pin.
        """
        removed = 0
        for path in self.record_files(workflow_id, version, plan_id):
            try:
                path.unlink()
            except FileNotFoundError:
                continue
            removed += 1
        return removed


class PinRegistry(_LayeredRecords):
    """One file per pin: `<root>/pins/<workflow>@<version>/<plan-id>`, holding the project path.

    Creating a file is atomic and needs no lock, and pins are only ever added.
    """

    def __init__(self, layers: list[Layer]) -> None:
        super().__init__(layers, "pins")

    def pinned_by(self, workflow_id: str, version: int) -> tuple[str, ...]:
        found: dict[str, None] = {}
        for root, folder in self.folders(workflow_id, version):
            for path in sorted(p for p in folder.iterdir() if p.is_file()):
                if root == self.project:
                    found[f"plan:{path.name}"] = None
                    continue
                plan_id = path.name.split("~")[0]
                origin = path.read_text(encoding="utf-8").strip()
                local = origin in ("", self.origin)
                found[f"plan:{plan_id}" if local else f"plan:{plan_id} ({origin})"] = None
        return tuple(found)

    def pin(self, workflow_id: str, version: int, plan_id: str) -> None:
        root = self.owner(workflow_id, version)
        folder = root / self.folder / f"{workflow_id}@{version}"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / self.name(root, plan_id)
        if not path.exists():
            path.write_text(self.origin + "\n", encoding="utf-8")


class RunRegistry(_LayeredRecords):
    """One JSON file per finished plan: `<root>/runs/<workflow>@<version>/<plan-id>.json`."""

    def __init__(self, layers: list[Layer]) -> None:
        super().__init__(layers, "runs", ".json")

    def record(self, workflow_id: str, version: int, run: RunRecord) -> None:
        root = self.owner(workflow_id, version)
        folder = root / self.folder / f"{workflow_id}@{version}"
        folder.mkdir(parents=True, exist_ok=True)
        body = json.dumps(asdict(run), indent=2) + "\n"
        fd, temp = tempfile.mkstemp(dir=folder, prefix=".run-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                file.write(body)
            os.replace(temp, folder / f"{self.name(root, run.plan_id)}.json")
        finally:
            Path(temp).unlink(missing_ok=True)

    def runs(self, workflow_id: str, version: int) -> tuple[RunRecord, ...]:
        found: list[RunRecord] = []
        for _, folder in self.folders(workflow_id, version):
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
