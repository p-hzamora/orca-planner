"""Reads the YAML program file. The diagram syntax lives in orca_planner.shared.mermaid."""

import re
from pathlib import Path
from typing import Any

import yaml

from orca_planner.bounded_context.planning.application.dtos.program_dto import (
    LinkDto,
    PlanSpecDto,
    ProgramSpecDto,
)
from orca_planner.exceptions.planning_errors import InvalidProgram
from orca_planner.shared.mermaid import (
    NODE_ID,
    Report,
    diagram_start,
    parse_flowchart,
)

_OUTPUT = re.compile(r"[A-Za-z0-9_.-]+")
_TOP_LEVEL = {"version", "id", "hitl", "diagram", "plans"}
_PLAN_KEYS = {"request", "workflow", "params"}


def _plan_lines(text: str) -> dict[str, int]:
    """File line of each entry under `plans:`."""
    try:
        root = yaml.compose(text)
    except yaml.YAMLError:
        return {}
    if isinstance(root, yaml.MappingNode):
        for key, value in root.value:
            if getattr(key, "value", None) == "plans" and isinstance(value, yaml.MappingNode):
                return {
                    str(entry.value): entry.start_mark.line + 1
                    for entry, _ in value.value
                    if isinstance(entry, yaml.ScalarNode)
                }
    return {}


class ProgramParser:
    def parse(self, text: str, base: Path) -> ProgramSpecDto:
        errors: list[dict[str, Any]] = []

        def add(
            plan: str | None,
            message: str,
            line: int | None = None,
            output: str | None = None,
        ) -> None:
            errors.append(
                {"plan": plan, "node": None, "output": output, "line": line, "message": message}
            )

        def fail() -> InvalidProgram:
            return InvalidProgram.of(errors)

        try:
            document = yaml.safe_load(text)
        except yaml.YAMLError as error:
            mark = getattr(error, "problem_mark", None)
            add(None, "invalid YAML", mark.line + 1 if mark else None)
            raise fail() from error
        if not isinstance(document, dict):
            add(None, "the program must be a map")
            raise fail()
        for key in document.keys() - _TOP_LEVEL:
            add(None, f"unknown key {str(key)!r}")
        if document.get("version", 1) != 1:
            add(None, "'version' must be 1")
        if not isinstance(document.get("id"), str):
            add(None, "'id' must be a string")
        if not isinstance(document.get("hitl"), bool):
            add(None, "'hitl' must be true or false")
        entries = document.get("plans")
        if not isinstance(entries, dict):
            add(None, "'plans' must be a map of node id to plan details")
            entries = {}
        if not isinstance(document.get("diagram"), str):
            add(None, "'diagram' must be a Mermaid flowchart string")
            raise fail()

        report = Report()
        graph = parse_flowchart(document["diagram"], diagram_start(text), report)
        for e in report.errors:
            add(e["node"], e["message"], e["line"])
        for key, kind in graph.kinds.items():
            if kind != "task":
                add(key, "plan nodes use [label]", graph.lines[key])
            if not NODE_ID.fullmatch(key):
                add(key, "id must match [a-z][a-z0-9_-]*", graph.lines[key])

        links: dict[tuple[str, str, str], LinkDto] = {}
        for source, target, label, line in graph.edges:
            if label is None:
                already = any(
                    e["line"] == line
                    and e["node"] == source
                    and e["message"] == "has an empty branch label"
                    for e in report.errors
                )
                if not already:
                    add(source, "edges name the outputs they hand over", line)
                continue
            for piece in (p.strip() for p in label.split(",")):
                if not piece:
                    add(source, "empty output name", line)
                elif not _OUTPUT.fullmatch(piece):
                    add(source, "invalid output name", line, piece)
                else:
                    links.setdefault(
                        (source, target, piece),
                        LinkDto(producer=source, consumer=target, output=piece, line=line),
                    )

        lines = _plan_lines(text)
        specs: list[PlanSpecDto] = []
        for key in entries:
            if str(key) not in graph.kinds:
                add(str(key), "has a plans entry but no node in the diagram", lines.get(str(key)))
        for key in graph.kinds:
            details = entries.get(key)
            if details is None:
                add(key, "node has no entry in 'plans'", graph.lines[key])
                continue
            spec = self._plan(key, details, base, lines.get(key), add)
            if spec is not None:
                specs.append(spec)
        if errors:
            raise fail()
        return ProgramSpecDto(
            id=document["id"],
            hitl=document["hitl"],
            plans=tuple(specs),
            links=tuple(links.values()),
        )

    @staticmethod
    def _plan(
        key: str, details: object, base: Path, line: int | None, add: Any
    ) -> PlanSpecDto | None:
        if not isinstance(details, dict) or not _PLAN_KEYS.issuperset(details):
            add(key, "details must be a map of request, workflow and params", line)
            return None
        request, workflow, params = (
            details.get("request"),
            details.get("workflow"),
            details.get("params", {}),
        )
        if not isinstance(request, str) or not isinstance(workflow, str):
            add(key, "'request' and 'workflow' must be strings", line)
            return None
        if not isinstance(params, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in params.items()
        ):
            add(key, "'params' must map names to strings", line)
            return None
        path = base / request
        try:
            body = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeError):
            add(key, f"cannot read request file {path}", line)
            return None
        return PlanSpecDto(id=key, request=body, workflow=workflow, params=params, line=line)
