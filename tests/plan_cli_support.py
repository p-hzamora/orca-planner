"""Shared helpers for the `plan_id`, `plan list`, `plan delete` and `task edit` tests (TS0).

Everything is driven through the public CLI with `--json`, so every helper works on both
storage backends (autouse `backend` fixture in `conftest.py`). The helpers use only commands
that exist today (`plan create`, `plan compile`, `plan bind`, `task create`, `step claim`,
`step complete`, `step fail`, `step retry`, `decision resolve`); each test asserts its own
preconditions before it exercises the new behaviour.

Nothing here imports `orca_planner` at module level except the CLI entry point and the
storage factory, so a missing new module fails the test that needs it, not the collection.
"""

import asyncio
import hashlib
import json
import shutil
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from rename_support import call, complete_step, link, plan_file, request, write_workflows

from orca_planner.interfaces.cli.bootstrap import CliState, make_storage

STORE = Path(".orca-planner")

STEP_TEMPLATE = (
    "id: {id}\nversion: 1\nkind: task\ndescription: {id}.\n{inputs}outputs: [{outputs}]\n"
    "prompt: Do it.\ndone_when: [done]\n"
)
# step definition -> (inputs, outputs)
STEPS: dict[str, tuple[list[str], list[str]]] = {
    "one-step": ([], ["done_out"]),
    "two-step": ([], ["done_out", "extra_out"]),
    "take-done": (["done_out"], ["taken"]),
    "take-extra": (["extra_out"], ["taken"]),
}
PICK_STEP = "id: pick\nversion: 1\nkind: decision\ndescription: Pick.\nprompt: Pick.\n"
# workflow -> single node `one` (or `use`) built from one step definition
SINGLE_NODE_WORKFLOWS = {
    "one": ("one", "one-step"),
    "two-out": ("one", "two-step"),
    "takes-done": ("use", "take-done"),
    "takes-extra": ("use", "take-extra"),
}
WORKFLOW_TEMPLATE = (
    "id: {id}\nversion: 1\nstatus: draft\ndescription: {id}.\ndiagram: |\n  flowchart TD\n"
    "    {node}[{node}]\nnodes:\n  {node}: {{uses: {step}@1}}\n"
)
# A decision that nobody settles by rule: a person resolves it (plan created with --hitl).
CHOOSE = """id: choose
version: 1
status: draft
description: choose.
diagram: |
  flowchart TD
    pick{Pick}
    pick -->|left| lhs[Left]
    pick -->|right| rhs[Right]
nodes:
  pick: {uses: pick@1}
  lhs: {uses: one-step@1}
  rhs: {uses: one-step@1}
"""
# A decision settled by rule from the `deep` parameter (plan created with --no-hitl).
FLAGGED = """id: flagged
version: 1
status: draft
description: flagged.
params:
  deep: {type: bool, default: false}
  mode: {type: str, default: fast}
diagram: |
  flowchart TD
    pick{Pick}
    pick -->|shallow| lhs[Left]
    pick -->|deep| rhs[Right]
nodes:
  pick: {uses: pick@1, resolve: deep if params.deep else shallow}
  lhs: {uses: one-step@1}
  rhs: {uses: one-step@1}
"""


def write_follow_up_workflows() -> None:
    """Add `one`, `two-out`, `takes-done`, `takes-extra`, `choose` and `flagged` to the store."""
    steps, flows = STORE / "steps", STORE / "workflows"
    for name, (inputs, outputs) in STEPS.items():
        text = STEP_TEMPLATE.format(
            id=name,
            inputs=f"inputs: [{', '.join(inputs)}]\n" if inputs else "",
            outputs=", ".join(outputs),
        )
        (steps / f"{name}@1.yaml").write_text(text)
    (steps / "pick@1.yaml").write_text(PICK_STEP)
    for name, (node, step) in SINGLE_NODE_WORKFLOWS.items():
        text = WORKFLOW_TEMPLATE.format(id=name, node=node, step=step)
        (flows / f"{name}@1.yaml").write_text(text)
    (flows / "choose@1.yaml").write_text(CHOOSE)
    (flows / "flagged@1.yaml").write_text(FLAGGED)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Empty project folder with the shared rename workflows and the follow-up workflows."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    for name in ("ORCA_PLANNER_STORE", "ORCA_PLANNER_PROJECT", "ORCA_PLANNER_ENV_FILE"):
        monkeypatch.delenv(name, raising=False)
    Path("requests").mkdir()
    write_workflows()
    write_follow_up_workflows()
    return tmp_path


# ------------------------------------------------------------------------------ building plans


def make_plan(
    capsys: pytest.CaptureFixture[str],
    plan_id: str,
    tasks: Mapping[str, str] | None = None,
    *,
    hitl: bool = False,
    takes: Mapping[str, str] | None = None,
) -> None:
    """Open plan `plan_id` (`plan create`) grown by `task create --plan`.

    `tasks` maps a task ID to a workflow name (`None` value: a task with no workflow);
    `takes` maps a consumer task ID to `PRODUCER:OUTPUT`.
    """
    call(capsys, "plan", "create", plan_id, "--hitl" if hitl else "--no-hitl", "--yes")
    for task, workflow in (tasks or {}).items():
        args = ["task", "create", task, request(task), "--plan", plan_id]
        if workflow is not None:
            args += ["--workflow", f"{workflow}@1"]
        if task in (takes or {}):
            args += ["--takes", (takes or {})[task]]
        call(capsys, *args, "--yes")


def compile_plan(
    capsys: pytest.CaptureFixture[str],
    plan_id: str,
    tasks: Mapping[str, str],
    links: list[dict[str, Any]] | None = None,
    *,
    hitl: bool = False,
) -> None:
    """Sealed plan from a plan file (`plan compile`)."""
    name = plan_file(plan_id, dict(tasks), links, name=f"{plan_id}.yaml", extra={"hitl": hitl})
    call(capsys, "plan", "compile", name, "--yes")


def populated(
    capsys: pytest.CaptureFixture[str], plan_id: str = "p", *, finished: bool = True
) -> None:
    """Plan `plan_id` with `a` (one) and `b` (takes-done) and the link `a.done_out -> b`.

    Task `a` is always finished (evidence, pin, run record); `b` too when `finished`.
    """
    make_plan(
        capsys,
        plan_id,
        {f"{plan_id}a": "one", f"{plan_id}b": "takes-done"},
        takes={f"{plan_id}b": f"{plan_id}a:done_out"},
    )
    finish_task(capsys, f"{plan_id}a")
    if finished:
        finish_task(capsys, f"{plan_id}b")


def finish_task(capsys: pytest.CaptureFixture[str], task: str) -> None:
    """Claim and complete every pending step of `task` with archived evidence."""
    steps = call(capsys, "task", "show", task)["steps"]
    for key, step in steps.items():
        if step["status"] == "pending":
            complete_step(capsys, task, key, f"{key}-fin")
    shown = call(capsys, "task", "show", task)["steps"]
    assert {s["status"] for s in shown.values()} <= {"completed", "skipped"}


def claim_step(
    capsys: pytest.CaptureFixture[str], task: str, step: str, assignment: str = "c-1"
) -> None:
    """Claim a step and leave it unsettled."""
    call(capsys, "step", "claim", task, step, assignment, "--worker", "w", "--yes")
    assert call(capsys, "task", "show", task)["steps"][step]["status"] == "claimed"


def bind_receipt(
    capsys: pytest.CaptureFixture[str], plan_id: str, workspace: str = "wt_abc"
) -> Any:
    """Coordinator workspace receipt for the plan (`plan bind`)."""
    receipt = call(capsys, "plan", "bind", plan_id, "--workspace", workspace, "--yes")
    assert receipt_files(plan_id)
    return receipt


def receipt_files(plan_id: str) -> list[Path]:
    """Receipt documents of the plan under the project store (either backend)."""
    return sorted(STORE.rglob(f"plan-{plan_id}.json"))


def write_request(name: str, text: str) -> str:
    """Write a request file in the working folder and return its path."""
    Path(name).write_text(text)
    return name


def detach_from_plan(plan_id: str) -> None:
    """Drop the plan record, leaving its tasks without a plan (an interrupted create/compile)."""
    if (STORE / "plans" / plan_id).is_dir():
        shutil.rmtree(STORE / "plans" / plan_id)
        return
    with closing(sqlite3.connect(STORE / "plans.sqlite3")) as conn, conn:
        conn.execute("DELETE FROM plan_tasks WHERE plan_id = ?", (plan_id,))
        conn.execute("DELETE FROM plans WHERE id = ?", (plan_id,))


def make_orphan(
    capsys: pytest.CaptureFixture[str], task: str, workflow: str = "one", *, hitl: bool = False
) -> None:
    """A task whose plan record is gone: `plan create TASK` (one-task shortcut), then detach."""
    call(
        capsys, "plan", "create", task, request(task), "--workflow", f"{workflow}@1",
        "--hitl" if hitl else "--no-hitl", "--yes",
    )  # fmt: skip
    detach_from_plan(task)


# --------------------------------------------------------------------------------- store facts


def snapshot() -> dict[str, str]:
    """Hash of every file of the project store (locks and SQLite internals excluded) and, for
    SQLite, a logical dump of the database: equal snapshots mean nothing observable changed."""
    found: dict[str, str] = {}
    if STORE.exists():
        for path in sorted(STORE.rglob("*")):
            skipped = path.name.endswith(".lock") or "sqlite3" in path.name
            if path.is_file() and not skipped:
                found[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    database = STORE / "plans.sqlite3"
    if database.exists():
        with closing(sqlite3.connect(database)) as conn:
            found["sqlite:dump"] = "\n".join(conn.iterdump())
    return found


def owned_files(task: str) -> dict[str, str]:
    """Hash of the folder, pins and run records that belong to one task (file facts only)."""
    paths = [p for p in (STORE / "tasks" / task).rglob("*") if p.is_file()]
    paths += [p for p in STORE.glob(f"pins/*/{task}") if p.is_file()]
    paths += [p for p in STORE.glob(f"runs/*/{task}.json") if p.is_file()]
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def evidence_files(task: str) -> int:
    folder = STORE / "tasks" / task / "evidence"
    return sum(1 for p in folder.rglob("*") if p.is_file())


def pin_files(task: str) -> int:
    return sum(1 for p in STORE.glob(f"pins/*/{task}") if p.is_file())


def run_files(task: str) -> int:
    return sum(1 for p in STORE.glob(f"runs/*/{task}.json") if p.is_file())


def expected_counts(
    capsys: pytest.CaptureFixture[str], plan_id: str, tasks: Sequence[str]
) -> dict[str, Any]:
    """What a `plan delete` of the plan removes, counted from the files, not from the CLI."""
    links = call(capsys, "plan", "show", plan_id)["links"]
    return {
        "plan_id": plan_id,
        "tasks": len(tasks),
        "links": len(links),
        "evidence_files": sum(evidence_files(t) for t in tasks),
        "pins": sum(pin_files(t) for t in tasks),
        "runs": sum(run_files(t) for t in tasks),
        "receipt": bool(receipt_files(plan_id)),
    }


def drop_task(backend: str, task: str) -> None:
    """Remove one task record behind the plan's back: the state a crash mid-delete leaves."""

    async def drop() -> None:
        async with make_storage(backend, store_path(backend)).write() as repository:
            await repository.delete_task(task)

    asyncio.run(drop())


def store_path(backend: str) -> Path:
    """Where the project store of the active backend lives."""
    return STORE / ("plans.sqlite3" if backend == "sqlite" else "")


def load_task(backend: str, task_id: str) -> Any:
    """The stored `Task` aggregate (read through the public storage factory)."""

    async def find() -> Any:
        async with make_storage(backend, store_path(backend)).write() as repository:
            task = await repository.find_task(task_id)
            assert task is not None
            return task

    return asyncio.run(find())


def load_plan(backend: str, plan_id: str) -> tuple[Any, dict[str, Any]]:
    """The stored `Plan` aggregate and its member `Task`s by id."""

    async def find() -> tuple[Any, dict[str, Any]]:
        async with make_storage(backend, store_path(backend)).write() as repository:
            plan = await repository.find_plan(plan_id)
            assert plan is not None
            tasks = {t: await repository.find_task(t) for t in plan.tasks}
            return plan, tasks

    return asyncio.run(find())


def sqlite_count(sql: str, *params: Any) -> int:
    """One integer out of the project SQLite store (the sqlite backend only)."""
    with closing(sqlite3.connect(STORE / "plans.sqlite3")) as conn:
        return int(conn.execute(sql, params).fetchone()[0])


# ------------------------------------------------------------------------ fault injection (T22)


def repository_type(backend: str, tmp_path: Path) -> type:
    """The class of the active backend's write repository, found through the public storage."""
    store = tmp_path / "probe" / ("plans.sqlite3" if backend == "sqlite" else "store")
    store.parent.mkdir(parents=True, exist_ok=True)

    async def find() -> type:
        async with make_storage(backend, store).write(create=True) as repository:
            return type(repository)

    return asyncio.run(find())


def fail_once(
    monkeypatch: pytest.MonkeyPatch, owner: type, name: str, *, after: bool = False
) -> Callable[[], list[tuple[Any, ...]]]:
    """Make `owner.name` raise once (an interrupted commit), then behave as before.

    By default the call raises instead of running. With `after=True` the original runs first
    and the call raises afterwards: the effect happened, then the commit failed (Q-002).
    Returns a function listing the calls that failed. `raising=False`: before the feature
    exists the attribute is simply absent and the command under test fails on its own.
    """
    original = getattr(owner, name, None)
    failures: list[tuple[Any, ...]] = []

    def flaky(self: object, *args: Any, **kwargs: Any) -> Any:
        if failures:
            assert original is not None
            return original(self, *args, **kwargs)
        failures.append(args)
        if after:
            assert original is not None
            original(self, *args, **kwargs)
        raise RuntimeError("interrupted")

    async def flaky_async(self: object, *args: Any, **kwargs: Any) -> Any:
        if failures:
            assert original is not None
            return await original(self, *args, **kwargs)
        failures.append(args)
        if after:
            assert original is not None
            await original(self, *args, **kwargs)
        raise RuntimeError("interrupted")

    is_async = asyncio.iscoroutinefunction(original)
    monkeypatch.setattr(owner, name, flaky_async if is_async else flaky, raising=False)
    return lambda: failures


def spy(
    monkeypatch: pytest.MonkeyPatch, owner: type, name: str, trace: list[str], label: str
) -> None:
    """Record `label` in `trace` each time `owner.name` runs, then run the original.

    `raising=False`: an attribute that does not exist yet is replaced by a spy that fails
    when called, so the test fails on the missing method and not on the setup.
    """
    original = getattr(owner, name, None)

    def spied(self: object, *args: Any, **kwargs: Any) -> Any:
        trace.append(label)
        assert original is not None, f"{owner.__name__}.{name} does not exist"
        return original(self, *args, **kwargs)

    async def spied_async(self: object, *args: Any, **kwargs: Any) -> Any:
        trace.append(label)
        assert original is not None, f"{owner.__name__}.{name} does not exist"
        return await original(self, *args, **kwargs)

    is_async = asyncio.iscoroutinefunction(original)
    monkeypatch.setattr(owner, name, spied_async if is_async else spied, raising=False)


def catalog_type(monkeypatch: pytest.MonkeyPatch) -> list[type]:
    """Capture the workflow catalog class built by the composition root (via `task delete`)."""
    found: list[type] = []
    build = CliState.build

    def capture(self: CliState, *args: Any, **kwargs: Any) -> Any:
        handlers = build(self, *args, **kwargs)
        found.append(type(handlers.delete_task.catalog))
        return handlers

    monkeypatch.setattr(CliState, "build", capture)
    return found


def captured_handlers(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    """Collect the `Handlers` the composition root builds for each CLI call."""
    built: list[Any] = []
    build = CliState.build

    def capture(self: CliState, *args: Any, **kwargs: Any) -> Any:
        handlers = build(self, *args, **kwargs)
        built.append(handlers)
        return handlers

    monkeypatch.setattr(CliState, "build", capture)
    return built


def error_text(error: Mapping[str, Any]) -> str:
    """Message, next steps and metadata of an error envelope as one lowercase string."""
    return json.dumps(error).lower()


__all__ = [
    "STORE",
    "bind_receipt",
    "call",
    "captured_handlers",
    "catalog_type",
    "claim_step",
    "compile_plan",
    "detach_from_plan",
    "drop_task",
    "error_text",
    "evidence_files",
    "expected_counts",
    "fail_once",
    "finish_task",
    "link",
    "load_plan",
    "load_task",
    "make_orphan",
    "make_plan",
    "owned_files",
    "pin_files",
    "populated",
    "project",
    "receipt_files",
    "repository_type",
    "request",
    "run_files",
    "snapshot",
    "spy",
    "sqlite_count",
    "store_path",
    "write_request",
]
