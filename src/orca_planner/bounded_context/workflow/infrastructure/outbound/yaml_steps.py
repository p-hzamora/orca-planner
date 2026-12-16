"""Steps as YAML files: ``<store>/steps/<id>@<version>.yaml``, one file per version."""

import hashlib
import json
import os
import re
import shlex
import subprocess
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import yaml

from orca_planner.bounded_context.workflow.domain.entities.step import (
    KINDS,
    STEP_ID,
    TOOL_KINDS,
    OptionalTool,
    Param,
    Requirements,
    Step,
    Worker,
)
from orca_planner.exceptions.base import PlannerError
from orca_planner.exceptions.workflow_errors import InvalidStep

FIELDS = {
    "id",
    "version",
    "kind",
    "description",
    "prompt",
    "inputs",
    "outputs",
    "writes",
    "reads_forbidden",
    "requires",
    "optional",
    "params",
    "done_when",
    "profile",
    "worker",
    "implements",
    "variant",
}
_LISTS = ("inputs", "outputs", "writes", "reads_forbidden", "done_when")


def _strings(value: object, name: str, problems: list[str]) -> tuple[str, ...]:
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        problems.append(f"{name} must be a list of strings")
        return ()
    return tuple(value)


def read_worker(value: object, problems: list[str]) -> Worker | None:
    """`worker: {model, effort}`; absent is None, and an empty map is an empty Worker.

    A legacy `agent` key is rejected with one problem naming `worker.model`.
    """
    if value is None:
        return None
    if not isinstance(value, dict):
        problems.append("worker must be a map with model and effort")
        return None
    if "agent" in value:
        problems.append(
            "worker.agent was replaced by worker.model: set worker.model to a model id "
            "such as claude-sonnet-5-5"
        )
    if unknown := sorted(str(k) for k in set(value) - {"agent", "model", "effort"}):
        problems.append(f"worker has unknown keys {unknown}")
    texts: dict[str, str | None] = {}
    for name in ("model", "effort"):
        item = value.get(name)
        if item is not None and not isinstance(item, str):
            problems.append(f"worker.{name} must be text")
            item = None
        texts[name] = item
    return Worker(model=texts["model"], effort=texts["effort"])


def encode_worker(worker: Worker) -> dict[str, str]:
    """Only the keys the worker sets."""
    return {
        name: value
        for name, value in (("model", worker.model), ("effort", worker.effort))
        if value is not None
    }


def _optional(value: object, problems: list[str]) -> tuple[OptionalTool, ...]:
    """`optional: [{skill: noesis, use: ..., otherwise: ...}]`."""
    if value is None:
        return ()
    shape = (
        "optional must be a list of maps with one of skill, agent or tool, a use and an otherwise"
    )
    if not isinstance(value, list):
        problems.append(shape)
        return ()
    tools: list[OptionalTool] = []
    for entry in value:
        kinds = [k for k in TOOL_KINDS if k in entry] if isinstance(entry, dict) else []
        if (
            not isinstance(entry, dict)
            or len(kinds) != 1
            or set(entry) - {*TOOL_KINDS, "use", "otherwise"}
            or not all(isinstance(entry.get(k, ""), str) for k in (kinds[0], "use", "otherwise"))
        ):
            problems.append(shape)
            continue
        tools.append(
            OptionalTool(
                kind=kinds[0],
                name=entry[kinds[0]],
                use=entry.get("use", ""),
                otherwise=entry.get("otherwise", ""),
            )
        )
    return tuple(tools)


class YamlStepCodec:
    def encode(self, step: Step) -> str:
        return encode(step)

    def decode(self, text: str) -> Step:
        try:
            data = yaml.safe_load(text)
        except yaml.YAMLError as error:
            raise InvalidStep(f"The step is not valid YAML: {error}") from error
        if not isinstance(data, dict):
            raise InvalidStep("A step document must be a YAML map.")
        problems: list[str] = []
        if unknown := sorted(str(k) for k in set(data) - FIELDS):
            problems.append(f"unknown fields {unknown}")
        for key in ("id", "kind", "description", "prompt"):
            if not isinstance(data.get(key), str):
                problems.append(f"{key} must be text")
        version = data.get("version", 1)
        if not isinstance(version, int) or isinstance(version, bool):
            problems.append("version must be a whole number")
            version = 1
        profile = data.get("profile")
        if profile is not None and not isinstance(profile, str):
            problems.append("profile must be text")
            profile = None
        role_fields: dict[str, str | None] = {}
        for name in ("implements", "variant"):
            item = data.get(name)
            if item is not None and not isinstance(item, str):
                problems.append(f"{name} must be text")
                item = None
            role_fields[name] = item
        worker = read_worker(data.get("worker"), problems)
        if worker == Worker():
            worker = None
        if data.get("kind") not in KINDS:
            problems.append(f"kind must be one of {list(KINDS)}")
        lists = {name: _strings(data.get(name), name, problems) for name in _LISTS}
        requires = data.get("requires") or {}
        if not isinstance(requires, dict) or set(requires) - {"skills", "agents", "tools"}:
            problems.append("requires must be a map with skills, agents and tools lists")
            requires = {}
        optional = _optional(data.get("optional"), problems)
        params: dict[str, Param] = {}
        raw_params = data.get("params") or {}
        if not isinstance(raw_params, dict):
            problems.append("params must be a map")
            raw_params = {}
        for key, spec in raw_params.items():
            spec = spec if isinstance(spec, dict) else {"default": spec}
            default = spec.get("default")
            if set(spec) - {"default", "description"} or not (
                default is None or isinstance(default, str | int | float | bool)
            ):
                problems.append(f"param {key!r} needs a scalar default and a description")
                continue
            if isinstance(default, bool):
                default = str(default).lower()  # YAML true/false, as a param value would be
            params[str(key)] = Param(
                default=None if default is None else str(default),
                description=str(spec.get("description") or ""),
            )
        if problems:
            raise InvalidStep("The step is invalid: " + "; ".join(problems), {"problems": problems})
        step = Step(
            id=data["id"],
            version=version,
            kind=data["kind"],
            description=data["description"],
            prompt=data["prompt"],
            requires=Requirements(
                skills=_strings(requires.get("skills"), "requires.skills", problems),
                agents=_strings(requires.get("agents"), "requires.agents", problems),
                tools=_strings(requires.get("tools"), "requires.tools", problems),
            ),
            optional=optional,
            params=params,
            profile=profile,
            worker=worker,
            implements=role_fields["implements"],
            variant=role_fields["variant"],
            **lists,
        )
        if problems:
            raise InvalidStep("The step is invalid: " + "; ".join(problems), {"problems": problems})
        step.validate()
        return step


class _Dumper(yaml.SafeDumper):
    pass


def _text(dumper: yaml.SafeDumper, value: str) -> yaml.ScalarNode:
    style = "|" if "\n" in value else None
    return dumper.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Dumper.add_representer(str, _text)


def encode(step: Step) -> str:
    document: dict[str, Any] = {
        "id": step.id,
        "version": step.version,
        "kind": step.kind,
        "description": step.description,
    }
    if step.profile is not None:
        document["profile"] = step.profile
    if step.worker is not None:
        document["worker"] = encode_worker(step.worker)
    if step.implements is not None:
        document["implements"] = step.implements
    if step.variant is not None:
        document["variant"] = step.variant
    for name in ("inputs", "outputs", "writes", "reads_forbidden"):
        if values := getattr(step, name):
            document[name] = list(values)
    needs = step.requires
    if needs.skills or needs.agents or needs.tools:
        document["requires"] = {
            k: list(v)
            for k, v in (("skills", needs.skills), ("agents", needs.agents), ("tools", needs.tools))
            if v
        }
    if step.optional:
        document["optional"] = [
            {t.kind: t.name, "use": t.use} | ({"otherwise": t.otherwise} if t.otherwise else {})
            for t in step.optional
        ]
    if step.params:
        document["params"] = {
            k: {"default": p.default, "description": p.description} for k, p in step.params.items()
        }
    # An empty prompt (an imported placeholder step) stays empty, not a lone newline.
    prompt = step.prompt
    document["prompt"] = prompt if not prompt or prompt.endswith("\n") else prompt + "\n"
    if step.done_when:
        document["done_when"] = list(step.done_when)
    return dump_yaml(document)


def dump_yaml(document: dict[str, Any]) -> str:
    """Step and workflow YAML: keys in the given order, multi-line text as literal blocks."""
    return yaml.dump(document, Dumper=_Dumper, sort_keys=False, allow_unicode=True, width=100)


@dataclass(frozen=True)
class Layer:
    name: str
    root: Path
    writable: bool


_VERSION_FILE = re.compile(r"([a-z][a-z0-9-]{0,63})@([1-9][0-9]*)\.yaml")


def version_file(folder: Path, item_id: str, version: int) -> Path:
    """`<folder>/<id>@<version>.yaml`, named like the `uses: id@version` reference."""
    return folder / f"{item_id}@{version}.yaml"


class _Item(Protocol):
    @property
    def id(self) -> str: ...

    @property
    def version(self) -> int: ...


class _Codec[T](Protocol):
    def decode(self, text: str) -> T: ...

    def encode(self, item: T) -> str: ...


class YamlVersionedStore[T: _Item]:
    """`<store>/<folder>/<id>@<version>.yaml` in every layer."""

    def __init__(
        self, layers: list[Layer], folder: str, codec: _Codec[T], error: type[PlannerError]
    ) -> None:
        self._layers = {layer.name: layer for layer in layers}
        self._folder = folder
        self._codec = codec
        self._error = error

    def layers(self) -> tuple[str, ...]:
        return tuple(self._layers)

    def writable(self, layer: str) -> bool:
        return self._layers[layer].writable

    def _root(self, layer: str) -> Path:
        return self._layers[layer].root / self._folder

    def _found(self, layer: str) -> set[tuple[str, int]]:
        """Every (id, version) one layer holds."""
        folder = self._root(layer)
        if not folder.is_dir():
            return set()
        matches = (_VERSION_FILE.fullmatch(p.name) for p in folder.iterdir() if p.is_file())
        return {(m.group(1), int(m.group(2))) for m in matches if m}

    def ids(self) -> set[str]:
        return {item_id for layer in self._layers for item_id, _ in self._found(layer)}

    def versions(self, item_id: str) -> list[tuple[str, int]]:
        if not STEP_ID.fullmatch(item_id):
            return []
        found: list[tuple[str, int]] = []
        for name in self._layers:
            found += sorted((name, v) for i, v in self._found(name) if i == item_id)
        return found

    def load(self, item_id: str, version: int, layer: str) -> T:
        path = version_file(self._root(layer), item_id, version)
        try:
            item = self._codec.decode(path.read_text(encoding="utf-8"))
        except PlannerError as error:
            raise self._error(f"{path}: {error.message}", error.metadata) from error
        except (OSError, UnicodeError) as error:
            raise self._error(f"Cannot read {path}.") from error
        if (item.id, item.version) != (item_id, version):
            raise self._error(f"{path} defines {item.id}@{item.version}; rename or fix it.")
        return item

    def save(self, item: T, layer: str) -> None:
        folder = self._root(layer)
        folder.mkdir(parents=True, exist_ok=True)
        fd, temp = tempfile.mkstemp(dir=folder, prefix=".item-", suffix=".yaml")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as file:
                file.write(self._codec.encode(item))
            os.replace(temp, version_file(folder, item.id, item.version))
        finally:
            Path(temp).unlink(missing_ok=True)

    def delete(self, item_id: str, version: int, layer: str) -> None:
        version_file(self._root(layer), item_id, version).unlink(missing_ok=True)


class YamlStepStore(YamlVersionedStore[Step]):
    """The step files, plus the lookup of steps by the role they implement."""

    def find_by_role(self, role: str, variant: str | None = None) -> list[tuple[str, Step]]:
        found: list[tuple[str, Step]] = []
        for layer in self.layers():
            latest: dict[str, int] = {}
            for step_id, version in self._found(layer):
                latest[step_id] = max(version, latest.get(step_id, 0))
            for step_id in sorted(latest):
                try:
                    step = self.load(step_id, latest[step_id], layer)
                except PlannerError:
                    continue
                if step.implements == role and (variant is None or step.variant == variant):
                    found.append((layer, step))
        return found


def step_store(layers: list[Layer]) -> YamlStepStore:
    return YamlStepStore(layers, "steps", YamlStepCodec(), InvalidStep)


_USES = re.compile(r"""uses:\s*["']?([a-z][a-z0-9-]*)@([1-9][0-9]*)""")


class ProjectRegistry:
    """<user_root>/projects/<tag>: one file per project that saved a workflow."""

    def __init__(self, user_root: Path, project_root: Path) -> None:
        self._user = user_root.resolve()
        self._project = project_root.resolve()
        tag = hashlib.sha1(str(self._project).encode()).hexdigest()[:8]  # noqa: S324
        self._dir = user_root / "projects"
        self._file = self._dir / tag

    def register(self) -> None:
        if self._project == self._user:
            return
        content = str(self._project) + "\n"
        try:
            if self._file.is_file() and self._file.read_text(encoding="utf-8") == content:
                return
            self._dir.mkdir(parents=True, exist_ok=True)
            fd, temp = tempfile.mkstemp(dir=self._dir, prefix=".project-")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as file:
                    file.write(content)
                os.replace(temp, self._file)
            finally:
                Path(temp).unlink(missing_ok=True)
        except (OSError, UnicodeError):
            return

    def others(self) -> tuple[Path, ...]:
        try:
            files = sorted(p for p in self._dir.iterdir() if p.is_file())
        except OSError:
            return ()
        found: set[Path] = set()
        for file in files:
            try:
                text = file.read_text(encoding="utf-8").strip()
            except (OSError, UnicodeError):
                continue
            if not text:
                continue
            root = Path(text)
            try:
                if not root.is_dir() or root.resolve() in (self._project, self._user):
                    continue
            except OSError:
                continue
            found.add(root)
        return tuple(sorted(found, key=str))


class RegisteringStore[T: _Item]:
    """Decorator over YamlVersionedStore: registers the project after saving to its layer."""

    def __init__(
        self,
        inner: YamlVersionedStore[T],
        registry: ProjectRegistry,
        project_layer: str = "project",
    ) -> None:
        self._inner = inner
        self._registry = registry
        self._project_layer = project_layer

    def layers(self) -> tuple[str, ...]:
        return self._inner.layers()

    def writable(self, layer: str) -> bool:
        return self._inner.writable(layer)

    def ids(self) -> set[str]:
        return self._inner.ids()

    def versions(self, item_id: str) -> list[tuple[str, int]]:
        return self._inner.versions(item_id)

    def load(self, item_id: str, version: int, layer: str) -> T:
        return self._inner.load(item_id, version, layer)

    def save(self, item: T, layer: str) -> None:
        self._inner.save(item, layer)
        if layer == self._project_layer:
            self._registry.register()

    def delete(self, item_id: str, version: int, layer: str) -> None:
        self._inner.delete(item_id, version, layer)


_WORKFLOW_USES = re.compile(r"""uses:\s*["']?workflow:([a-z][a-z0-9-]*)@([1-9][0-9]*)""")


def _workflow_files(project: Path, user: Path) -> Iterator[tuple[str, str]]:
    """(reference name, text) of every workflow file: this project, the user store, then every
    other registered project. Files of other projects carry their root in the name."""
    roots: list[tuple[Path, str]] = [(project, "")]
    if user.resolve() != project.resolve():
        roots.append((user, ""))
    roots += [(other, f" ({other})") for other in ProjectRegistry(user, project).others()]
    for root, suffix in roots:
        folder = root / "workflows"
        try:
            if not folder.is_dir():
                continue
            paths = sorted(folder.glob("*@*.yaml"))
        except OSError:
            continue
        for path in paths:
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                continue
            yield f"workflow:{path.stem}{suffix}", text


class WorkflowStepUsage:
    """Finds pins by scanning workflow files for `uses: ID@VERSION`: this project, the user
    store, then every other registered project."""

    def __init__(self, project: Path, user: Path) -> None:
        self._project = project
        self._user = user

    def pinned_by(self, step_id: str, version: int) -> tuple[str, ...]:
        return tuple(
            name
            for name, text in _workflow_files(self._project, self._user)
            if any(
                (m.group(1), int(m.group(2))) == (step_id, version) for m in _USES.finditer(text)
            )
        )


class WorkflowReferenceUsageAdapter:
    """Finds workflows that use a workflow by scanning workflow files for
    `uses: workflow:ID@V`, over the same roots as WorkflowStepUsage.
    `pinned_by(id, v)` -> `('workflow:outer@1', ...)`."""

    def __init__(self, project: Path, user: Path) -> None:
        self._project = project
        self._user = user

    def pinned_by(self, workflow_id: str, version: int) -> tuple[str, ...]:
        return tuple(
            name
            for name, text in _workflow_files(self._project, self._user)
            if any(
                (m.group(1), int(m.group(2))) == (workflow_id, version)
                for m in _WORKFLOW_USES.finditer(text)
            )
        )


class _PinLog(Protocol):
    def pinned_by(self, workflow_id: str, version: int) -> tuple[str, ...]: ...

    def pin(self, workflow_id: str, version: int, task_id: str) -> None: ...

    def forget(self, workflow_id: str, version: int) -> None: ...

    def holds(self, workflow_id: str, version: int, task_id: str) -> int: ...

    def release(self, workflow_id: str, version: int, task_id: str) -> int: ...


class WorkflowUsageAdapter:
    """IWorkflowUsage for workflows: task pins first, then the workflows that use the version.
    `pin` and `forget` go to the pin registry."""

    def __init__(self, pins: _PinLog, references: WorkflowReferenceUsageAdapter) -> None:
        self._pins = pins
        self._references = references

    def pinned_by(self, workflow_id: str, version: int) -> tuple[str, ...]:
        return (
            *self._pins.pinned_by(workflow_id, version),
            *self._references.pinned_by(workflow_id, version),
        )

    def pin(self, workflow_id: str, version: int, task_id: str) -> None:
        self._pins.pin(workflow_id, version, task_id)

    def forget(self, workflow_id: str, version: int) -> None:
        self._pins.forget(workflow_id, version)

    def holds(self, workflow_id: str, version: int, task_id: str) -> int:
        return self._pins.holds(workflow_id, version, task_id)

    def release(self, workflow_id: str, version: int, task_id: str) -> int:
        return self._pins.release(workflow_id, version, task_id)


class CommandCapabilityProbe:
    """Runs the configured probe; it prints {"skills": [...], "agents": [...]} as JSON."""

    def __init__(self, command: str | None, timeout: float = 15.0) -> None:
        self.command = command
        self.timeout = timeout
        self._result: tuple[frozenset[str], frozenset[str]] | str | None = None

    def installed(self) -> tuple[frozenset[str], frozenset[str]] | str:
        """The probe's answer, asked once per instance."""
        if self._result is None:
            self._result = self._run()
        return self._result

    def _run(self) -> tuple[frozenset[str], frozenset[str]] | str:
        if not self.command:
            return "no [capabilities] probe is configured, so requirements were not checked"
        try:
            process = subprocess.run(
                shlex.split(self.command),
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
            if process.returncode != 0:
                return f"the capability probe exited with {process.returncode}"
            data = json.loads(process.stdout)
            skills, agents = data.get("skills", []), data.get("agents", [])
            if not all(isinstance(v, list) for v in (skills, agents)):
                return "the capability probe must print skills and agents lists"
            return frozenset(map(str, skills)), frozenset(map(str, agents))
        except (OSError, ValueError, subprocess.TimeoutExpired, AttributeError) as error:
            return f"the capability probe failed: {error}"
