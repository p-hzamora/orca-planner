"""Reads the YAML plan file: its tasks and the links between them."""

import re
from pathlib import Path
from typing import Any

import yaml

from orca_planner.bounded_context.planning.application.dtos.plan_dto import (
    LinkDto,
    PlanSpecDto,
    TaskSpecDto,
)
from orca_planner.bounded_context.planning.domain.entities.identifiers import ENTITY_ID
from orca_planner.bounded_context.planning.domain.entities.link import (
    DEFAULT_LINK_MODE,
    LinkMode,
)
from orca_planner.exceptions.planning_errors import InvalidPlanFile

_OUTPUT = re.compile(r"[A-Za-z0-9_.-]+")
_TOP_LEVEL = {"version", "id", "hitl", "tasks", "links"}
_TASK_KEYS = {"request", "workflow", "params"}
_LINK_KEYS = {"from", "to", "outputs", "mode", "metadata"}
_DIAGRAM_REMOVED = (
    "'diagram' is no longer a plan key: declare each relation under 'links:' "
    "with from, to, outputs, mode and metadata"
)


def _lines(text: str) -> tuple[dict[str, int], list[int]]:
    """File line of each entry under `tasks:` and of each item under `links:`."""
    try:
        root = yaml.compose(text)
    except yaml.YAMLError:
        return {}, []
    tasks: dict[str, int] = {}
    links: list[int] = []
    if isinstance(root, yaml.MappingNode):
        for key, value in root.value:
            name = getattr(key, "value", None)
            if name == "tasks" and isinstance(value, yaml.MappingNode):
                tasks = {
                    str(entry.value): entry.start_mark.line + 1
                    for entry, _ in value.value
                    if isinstance(entry, yaml.ScalarNode)
                }
            elif name == "links" and isinstance(value, yaml.SequenceNode):
                links = [item.start_mark.line + 1 for item in value.value]
    return tasks, links


def _is_json(value: object) -> bool:
    match value:
        case None | bool() | int() | float() | str():
            return True
        case list():
            return all(_is_json(item) for item in value)
        case dict():
            return all(isinstance(k, str) and _is_json(v) for k, v in value.items())
        case _:
            return False


class PlanParserAdapter:
    """Implements `IPlanParser`: builds a `PlanSpecDto` or raises `InvalidPlanFile`."""

    def parse(self, text: str, base: Path) -> PlanSpecDto:
        errors: list[dict[str, Any]] = []

        def add(
            task: str | None,
            message: str,
            line: int | None = None,
            output: str | None = None,
        ) -> None:
            errors.append(
                {"task": task, "node": None, "output": output, "line": line, "message": message}
            )

        try:
            document = yaml.safe_load(text)
        except yaml.YAMLError as error:
            mark = getattr(error, "problem_mark", None)
            add(None, "invalid YAML", mark.line + 1 if mark else None)
            raise InvalidPlanFile.of(errors) from error
        if not isinstance(document, dict):
            add(None, "the plan must be a map")
            raise InvalidPlanFile.of(errors)
        for key in document:
            if key == "diagram":
                add(None, _DIAGRAM_REMOVED)
            elif key not in _TOP_LEVEL:
                add(None, f"unknown key {str(key)!r}")
        if document.get("version", 1) != 1:
            add(None, "'version' must be 1")
        if not isinstance(document.get("id"), str):
            add(None, "'id' must be a string")
        if not isinstance(document.get("hitl"), bool):
            add(None, "'hitl' must be true or false")
        entries = document.get("tasks")
        if not isinstance(entries, dict) or not entries:
            add(None, "'tasks' must be a map of task ID to task details")
            entries = {}

        task_lines, link_lines = _lines(text)
        specs: list[TaskSpecDto] = []
        for key, details in entries.items():
            line = task_lines.get(str(key))
            if not isinstance(key, str) or not ENTITY_ID.fullmatch(key):
                add(str(key), f"id must match {ENTITY_ID.pattern}", line)
                continue
            spec = self._task(key, details, base, line, add)
            if spec is not None:
                specs.append(spec)

        links = self._links(document.get("links", []), set(map(str, entries)), link_lines, add)
        if errors:
            raise InvalidPlanFile.of(errors)
        return PlanSpecDto(
            id=document["id"],
            hitl=document["hitl"],
            tasks=tuple(specs),
            links=tuple(links),
        )

    @staticmethod
    def _links(raw: object, tasks: set[str], lines: list[int], add: Any) -> list[LinkDto]:
        if raw is None:
            return []
        if not isinstance(raw, list):
            add(None, "'links' must be a list of links")
            return []
        links: list[LinkDto] = []
        seen: set[tuple[str, str]] = set()
        for index, item in enumerate(raw):
            line = lines[index] if index < len(lines) else None
            link = PlanParserAdapter._link(item, tasks, line, add)
            if link is None:
                continue
            pair = (link.from_task, link.to_task)
            if pair in seen:
                add(
                    link.to_task,
                    f"link {link.from_task} -> {link.to_task} is declared twice",
                    line,
                )
                continue
            seen.add(pair)
            links.append(link)
        return links

    @staticmethod
    def _link(item: object, tasks: set[str], line: int | None, add: Any) -> LinkDto | None:
        if not isinstance(item, dict) or not _LINK_KEYS.issuperset(item):
            add(None, "a link must be a map of from, to, outputs, mode and metadata", line)
            return None
        source, target = item.get("from"), item.get("to")
        if not isinstance(source, str) or not isinstance(target, str):
            add(None, "'from' and 'to' of a link must be task IDs", line)
            return None
        ok = True
        for name in (source, target):
            if name not in tasks:
                add(name, "link names an unknown task", line)
                ok = False
        mode = item.get("mode", DEFAULT_LINK_MODE.value)
        if mode not in {m.value for m in LinkMode}:
            add(target, f"'mode' must be one of {[m.value for m in LinkMode]}", line)
            return None
        raw = item.get("outputs")
        outputs: tuple[str, ...] = ()
        if raw is None:
            if mode == LinkMode.AFTER_OUTPUT:
                add(target, f"link {source} -> {target} needs 'outputs' (after-output)", line)
                ok = False
        elif not isinstance(raw, list) or not all(isinstance(o, str) for o in raw):
            add(target, "'outputs' must be a list of output names", line)
            ok = False
        else:
            if mode == LinkMode.AFTER_OUTPUT and not raw:
                add(target, f"link {source} -> {target} needs at least one output", line)
                ok = False
            for output in raw:
                if not _OUTPUT.fullmatch(output):
                    add(target, "invalid output name", line, output)
                    ok = False
            outputs = tuple(raw)
        metadata = item.get("metadata", {})
        if metadata is None:
            metadata = {}
        if not isinstance(metadata, dict) or not _is_json(metadata):
            add(target, "'metadata' must be a map of text keys to plain values", line)
            ok = False
        if not ok:
            return None
        return LinkDto(
            from_task=source,
            to_task=target,
            outputs=outputs,
            mode=mode,
            metadata=metadata,
            line=line,
        )

    @staticmethod
    def _task(
        key: str, details: object, base: Path, line: int | None, add: Any
    ) -> TaskSpecDto | None:
        if not isinstance(details, dict) or not _TASK_KEYS.issuperset(details):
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
        return TaskSpecDto(id=key, request=body, workflow=workflow, params=params, line=line)
