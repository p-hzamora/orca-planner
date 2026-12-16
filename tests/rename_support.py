"""Shared helpers for the plan > task > step rename tests (new vocabulary only).

Nothing here imports `orca_planner` at module level except the CLI entry point, so a missing
new module fails the test that needs it and not the collection of the whole file.
"""

import json
from pathlib import Path
from typing import Any

import pytest
import yaml

from orca_planner.interfaces.cli.app import run

STEP_TEMPLATE = """id: {id}
version: 1
kind: task
description: {id}.
{inputs}outputs: [{outputs}]
{writes}prompt: Do it.
done_when: [done]
"""

# step definition id -> (inputs, outputs, writes)
STEP_DEFINITIONS: dict[str, tuple[list[str], list[str], list[str]]] = {
    "pcontract": ([], ["contract"], ["api/contract/**"]),
    "prest": ([], ["api_done"], ["api/**"]),
    "cuse": (["contract"], ["client"], []),
    "cfinish": ([], ["finished"], []),
    "standalone": ([], ["page"], ["site/**"]),
    "exclusive": ([], ["only_out"], ["shared/**"]),
}

# workflow id -> (mermaid body lines, node -> step definition)
WORKFLOWS: dict[str, tuple[list[str], dict[str, str]]] = {
    "producer": (
        ["contract[Contract] --> rest[Rest]"],
        {"contract": "pcontract", "rest": "prest"},
    ),
    "consumer": (
        ["use[Use contract] --> finish[Finish]"],
        {"use": "cuse", "finish": "cfinish"},
    ),
    "standalone": (["page[Page]"], {"page": "standalone"}),
    "exclusive": (["only[Only]"], {"only": "exclusive"}),
}


def write_workflows() -> None:
    """Write the step definitions and workflows used by every rename test."""
    steps = Path(".orca-planner/steps")
    flows = Path(".orca-planner/workflows")
    steps.mkdir(parents=True, exist_ok=True)
    flows.mkdir(parents=True, exist_ok=True)
    for name, (inputs, outputs, writes) in STEP_DEFINITIONS.items():
        text = STEP_TEMPLATE.format(
            id=name,
            inputs=f"inputs: [{', '.join(inputs)}]\n" if inputs else "",
            outputs=", ".join(outputs),
            writes=f"writes: {json.dumps(writes)}\n" if writes else "",
        )
        (steps / f"{name}@1.yaml").write_text(text)
    for name, (lines, nodes) in WORKFLOWS.items():
        diagram = "".join(f"    {line}\n" for line in lines)
        body = "".join(f"  {node}: {{uses: {step}@1}}\n" for node, step in nodes.items())
        (flows / f"{name}@1.yaml").write_text(
            f"id: {name}\nversion: 1\nstatus: draft\ndescription: {name}.\n"
            f"diagram: |\n  flowchart TD\n{diagram}nodes:\n{body}"
        )


@pytest.fixture
def isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Empty project folder with the workflows above and a `requests/` folder."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    for name in ("ORCA_PLANNER_STORE", "ORCA_PLANNER_PROJECT", "ORCA_PLANNER_ENV_FILE"):
        monkeypatch.delenv(name, raising=False)
    Path("requests").mkdir()
    write_workflows()
    return tmp_path


@pytest.fixture
def bare(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Empty project folder with no workflows and no store."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    for name in ("ORCA_PLANNER_STORE", "ORCA_PLANNER_PROJECT", "ORCA_PLANNER_ENV_FILE"):
        monkeypatch.delenv(name, raising=False)
    return tmp_path


@pytest.fixture
def file_store(isolated: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """`isolated`, forced onto the file backend; returns the store folder."""
    monkeypatch.setenv("ORCA_PLANNER_BACKEND", "file")
    return isolated / ".orca-planner"


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    """Run a command with `--json`; return `result` on success and `error` otherwise."""
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


def text_of(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> str:
    """Run a command without `--json`; return stdout and stderr together."""
    status = run(list(args))
    captured = capsys.readouterr()
    assert status == code, captured
    return captured.out + captured.err


def request(name: str) -> str:
    """Write `requests/<name>.md` and return its path."""
    path = Path("requests") / f"{name}.md"
    path.write_text(f"Build {name}.")
    return str(path)


def plan_file(
    plan_id: str,
    tasks: dict[str, str],
    links: list[dict[str, Any]] | None = None,
    *,
    name: str = "plan.yaml",
    extra: dict[str, Any] | None = None,
) -> str:
    """Write a plan file in the new format; `tasks` maps task ID to workflow name."""
    body: dict[str, Any] = {
        "version": 1,
        "id": plan_id,
        "hitl": False,
        "tasks": {
            task: {"request": request(task), "workflow": f"{workflow}@1"}
            for task, workflow in tasks.items()
        },
        "links": links or [],
        **(extra or {}),
    }
    Path(name).write_text(yaml.safe_dump(body, sort_keys=False))
    return name


def link(
    source: str, target: str, outputs: list[str] | None = None, mode: str | None = None, **more: Any
) -> dict[str, Any]:
    """A plan-file link entry (`from`, `to`, ...)."""
    entry: dict[str, Any] = {"from": source, "to": target}
    if outputs is not None:
        entry["outputs"] = outputs
    if mode is not None:
        entry["mode"] = mode
    return entry | more


def complete_step(capsys: pytest.CaptureFixture[str], task: str, step: str, assignment: str) -> Any:
    """Claim a step and complete it, archiving a real file for every declared output."""
    spec = call(capsys, "task", "show", task)["steps"][step]["spec"]
    call(capsys, "step", "claim", task, step, assignment, "--worker", "w", "--yes")
    outputs: dict[str, str] = {}
    for name in spec["outputs"]:
        path = Path(f"artifacts/{task}/{step}/{name}.md")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"{name} of {task}:{step}")
        outputs[name] = str(path)
    Path("evidence.json").write_text(
        json.dumps({"outputs": outputs, "criteria": dict.fromkeys(spec["criteria"], "ok")})
    )
    return call(capsys, "step", "complete", task, step, assignment, "evidence.json", "--yes")


SERVICE_TASKS = {"api": "producer", "backend": "consumer", "frontend": "consumer"}
SERVICE_LINKS = [
    link("api", "backend", ["contract"]),
    link("api", "frontend", ["contract"]),
]


def compile_service(capsys: pytest.CaptureFixture[str], plan_id: str = "svc") -> Any:
    """Compile the api -> backend/frontend plan used by most behavioural tests."""
    name = plan_file(plan_id, SERVICE_TASKS, SERVICE_LINKS)
    return call(capsys, "plan", "compile", name, "--yes")
