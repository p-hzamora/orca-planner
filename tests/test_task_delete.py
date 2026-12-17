"""`task delete`: removes a task with its events, evidence, pins and run records.

Every test docstring carries its design kind. Kind `new` fails before the feature exists;
kind `guard` passes today and must keep passing. Everything is driven through the CLI with
`--json` and runs on both storage backends (autouse `backend` fixture).
"""

import asyncio
import hashlib
import json
import os
import shutil
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from orca_planner.interfaces.cli.app import run
from orca_planner.interfaces.cli.bootstrap import CliState, make_storage

STEP = """id: one-step
version: 1
kind: task
description: One thing.
outputs: [done_out]
prompt: Do it.
done_when: [done]
"""

WORKFLOW = """id: {id}
version: 1
status: draft
description: {id}.
diagram: |
  flowchart TD
    one[One]
nodes:
  one: {{uses: one-step@1}}
"""

INNER = """id: inner
version: 1
status: draft
description: inner.
outputs: [done_out]
diagram: |
  flowchart TD
    one[One]
nodes:
  one: {uses: one-step@1}
"""

OUTER = """id: outer
version: 1
status: draft
description: outer.
diagram: |
  flowchart TD
    review[[Review]]
nodes:
  review: {uses: workflow:inner@1}
"""

PRODUCER_STEP = """id: make-contract
version: 1
kind: task
description: Produces a contract.
outputs: [contract]
prompt: Produce it.
done_when: [done]
"""

CONSUMER_STEP = """id: use-contract
version: 1
kind: task
description: Uses a contract.
inputs: [contract]
outputs: [result]
prompt: Use it.
done_when: [done]
"""

PLAN_WORKFLOWS = {
    "producer": ("make", "make-contract"),
    "consumer": ("use", "use-contract"),
}


@pytest.fixture(autouse=True)
def isolate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ORCA_PLANNER_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv("ORCA_PLANNER_STORE", raising=False)
    CREATED.clear()
    Path("request.md").write_text("Build the thing.")


def call(capsys: pytest.CaptureFixture[str], *args: str, code: int = 0) -> Any:
    status = run([*args, "--json"])
    out = json.loads(capsys.readouterr().out)
    assert status == code, out
    return out["result" if code == 0 else "error"]


def home() -> Path:
    return Path(os.environ["ORCA_PLANNER_HOME"])


def write_definition(root: Path, kind: str, name: str, text: str) -> None:
    path = root / kind / f"{name}@1.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def stock(workflow: str = "quick", *, user: bool = False) -> None:
    """Save the step `one-step` and the one-task workflow `workflow` to the chosen store."""
    root = home() if user else Path(".orca-planner")
    write_definition(root, "steps", "one-step", STEP)
    write_definition(root, "workflows", workflow, WORKFLOW.format(id=workflow))


def detach_from_plan(plan_id: str) -> None:
    """Drop the plan record that `plan create` wrote around the task, leaving a planless task.

    A task in a plan is never deleted (`task_in_plan`); the delete mechanics under test act on
    a task no plan holds, such as the leftover of an interrupted create.
    """
    root = Path(".orca-planner")
    if (root / "plans" / plan_id).is_dir():
        shutil.rmtree(root / "plans" / plan_id)
        return
    with sqlite3.connect(root / "plans.sqlite3") as conn:
        conn.execute("DELETE FROM plan_tasks WHERE plan_id = ?", (plan_id,))
        conn.execute("DELETE FROM plans WHERE id = ?", (plan_id,))


CREATED: dict[str, list[str]] = {}


def make_plan(
    capsys: pytest.CaptureFixture[str], plan_id: str, workflow: str | None = "quick"
) -> Any:
    args = ["plan", "create", plan_id, "request.md"]
    if workflow is not None:
        args += ["--workflow", workflow]
    args += ["--no-hitl", "--yes"]
    created = call(capsys, *args)
    CREATED[plan_id] = args
    detach_from_plan(plan_id)
    return created


def finish_plan(capsys: pytest.CaptureFixture[str], plan_id: str) -> None:
    """Claim and complete every task of a plan, archiving a real file for each output.

    Step commands refuse a task with no plan, so a plan that `make_plan` detached is adopted
    again by repeating its create, and detached once more when the work is done.
    """
    adopted = plan_id in CREATED
    if adopted:
        call(capsys, *CREATED[plan_id])
    try:
        finish_adopted(capsys, plan_id)
    finally:
        if adopted:
            detach_from_plan(plan_id)


def finish_adopted(capsys: pytest.CaptureFixture[str], plan_id: str) -> None:
    tasks = call(capsys, "task", "show", plan_id)["steps"]
    for key, task in tasks.items():
        definition = task["spec"]
        call(capsys, "step", "claim", plan_id, key, f"{key}-1", "--worker", "w", "--yes")
        outputs: dict[str, str] = {}
        for name in definition["outputs"]:
            path = Path(f"artifacts/{plan_id}/{key}/{name}.md")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(f"{name} of {plan_id}:{key}")
            outputs[name] = str(path)
        evidence = {"outputs": outputs, "criteria": dict.fromkeys(definition["criteria"], "ok")}
        Path("evidence.json").write_text(json.dumps(evidence))
        call(capsys, "step", "complete", plan_id, key, f"{key}-1", "evidence.json", "--yes")


def tag() -> str:
    """The suffix of this project's records in the user store."""
    return hashlib.sha1(str(Path(".orca-planner").resolve()).encode()).hexdigest()[:8]


def records(root: Path) -> list[str]:
    """Names of the pin and run files under a store root."""
    found = [p.name for kind in ("pins", "runs") for p in (root / kind).glob("*/*") if p.is_file()]
    return sorted(found)


def own_records(root: Path, plan_id: str) -> list[str]:
    """Pin and run files that name the plan, in the project or the user form."""
    names = {plan_id, f"{plan_id}.json"}
    return [n for n in records(root) if n in names or n.startswith(f"{plan_id}~")]


def evidence_files(plan_id: str) -> int:
    folder = Path(".orca-planner/tasks") / plan_id / "evidence"
    return sum(1 for p in folder.rglob("*") if p.is_file())


def plan_files(plan_id: str) -> dict[str, bytes]:
    """Every file that belongs to a plan in the project store, with its bytes."""
    root = Path(".orca-planner")
    paths = [p for p in (root / "tasks" / plan_id).rglob("*") if p.is_file()]
    paths += [p for p in root.glob(f"pins/*/{plan_id}") if p.is_file()]
    paths += [p for p in root.glob(f"runs/*/{plan_id}.json") if p.is_file()]
    return {str(p): p.read_bytes() for p in paths}


def store_files() -> dict[str, bytes]:
    """Plans, pins and runs of the project store (not the sqlite file, which a lock touches)."""
    root = Path(".orca-planner")
    found = [p for kind in ("tasks", "pins", "runs") for p in (root / kind).rglob("*")]
    return {str(p): p.read_bytes() for p in found if p.is_file() and p.suffix != ".lock"}


def is_unknown(capsys: pytest.CaptureFixture[str], plan_id: str) -> bool:
    return bool(call(capsys, "task", "show", plan_id, code=1)["code"] == "unknown_task")


def finished_plan(capsys: pytest.CaptureFixture[str], plan_id: str = "p1") -> None:
    stock()
    make_plan(capsys, plan_id)
    finish_plan(capsys, plan_id)


def repository_type(backend: str, tmp_path: Path) -> type:
    """The class of the active backend's plan repository, found through the public storage."""
    store = tmp_path / "probe" / ("plans.sqlite3" if backend == "sqlite" else "store")
    store.parent.mkdir(parents=True, exist_ok=True)

    async def find() -> type:
        async with make_storage(backend, store).write(create=True) as repository:
            return type(repository)

    return asyncio.run(find())


# ------------------------------------------------------------------------------- store facts


def test_guard_store_layout_the_delete_relies_on(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: guard. Pin and run record names, and the evidence path, are what delete targets."""
    stock()
    make_plan(capsys, "p1")
    pin = Path(".orca-planner/pins/quick@1/p1")
    assert pin.read_text() == str(Path(".orca-planner").resolve()) + "\n"
    assert not Path(".orca-planner/runs/quick@1/p1.json").exists()
    finish_plan(capsys, "p1")
    assert Path(".orca-planner/runs/quick@1/p1.json").is_file()
    assert evidence_files("p1") == 1
    assert call(capsys, "workflow", "show", "quick@1")["pinned_by"] == ["task:p1"]


# --------------------------------------------------------------------------------------- A, B


def test_delete_removes_plan_pin_run_and_evidence(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. A, AC1, AC6."""
    finished_plan(capsys)
    result = call(capsys, "task", "delete", "p1", "--yes")
    assert result["task_id"] == "p1"
    assert result["outcome"] == "deleted"
    assert result["evidence_files"] >= 1
    assert (result["pins"], result["runs"]) == (1, 1)
    assert is_unknown(capsys, "p1")
    assert call(capsys, "task", "list") == {"tasks": []}
    assert not Path(".orca-planner/tasks/p1").exists()
    assert own_records(Path(".orca-planner"), "p1") == []


def test_delete_removes_user_store_records_of_this_project(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Kind: new. B, AC1."""
    stock(user=True)
    make_plan(capsys, "p1")
    finish_plan(capsys, "p1")
    pin = home() / "pins/quick@1" / f"p1~{tag()}"
    run_file = home() / "runs/quick@1" / f"p1~{tag()}.json"
    assert pin.is_file() and run_file.is_file()
    result = call(capsys, "task", "delete", "p1", "--yes")
    assert (result["pins"], result["runs"]) == (1, 1)
    assert not pin.exists()
    assert not run_file.exists()
    assert call(capsys, "workflow", "show", "quick@1")["pinned_by"] == []


def test_delete_keeps_another_projects_user_store_records(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kind: new. B2, AC4: same plan ID and user store, another project."""
    stock(user=True)
    tags: dict[str, str] = {}
    for project in ("x", "y"):
        (tmp_path / project).mkdir()
        monkeypatch.chdir(tmp_path / project)
        Path("request.md").write_text("Build the thing.")
        make_plan(capsys, "p1")
        finish_plan(capsys, "p1")
        tags[project] = tag()
    assert tags["x"] != tags["y"]

    monkeypatch.chdir(tmp_path / "x")
    call(capsys, "task", "delete", "p1", "--yes")
    assert [p.name for p in (home() / "pins/quick@1").iterdir()] == [f"p1~{tags['y']}"]
    assert [p.name for p in (home() / "runs/quick@1").iterdir()] == [f"p1~{tags['y']}.json"]
    monkeypatch.chdir(tmp_path / "y")
    assert call(capsys, "task", "show", "p1")["id"] == "p1"


# --------------------------------------------------------------------------------------- C, G


def test_delete_keeps_the_other_plans_pin(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. C, AC4."""
    stock()
    for plan_id in ("p1", "p2"):
        make_plan(capsys, plan_id)
        finish_plan(capsys, plan_id)
    before = plan_files("p2")
    assert before
    call(capsys, "task", "delete", "p1", "--yes")
    assert call(capsys, "workflow", "show", "quick@1")["pinned_by"] == ["task:p2"]
    assert plan_files("p2") == before
    assert call(capsys, "task", "show", "p2")["id"] == "p2"
    assert is_unknown(capsys, "p1")


def test_id_prefix_is_not_a_match(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. G, AC4: `p1` must not touch `p10`."""
    stock()
    for plan_id in ("p1", "p10"):
        make_plan(capsys, plan_id)
        finish_plan(capsys, plan_id)
    before = plan_files("p10")
    shown = call(capsys, "task", "show", "p10")
    assert evidence_files("p10") >= 1
    call(capsys, "task", "delete", "p1", "--yes")
    assert plan_files("p10") == before
    assert call(capsys, "task", "show", "p10") == shown
    assert call(capsys, "workflow", "show", "quick@1")["pinned_by"] == ["task:p10"]


# ------------------------------------------------------------------------------- D1, D2, I2


def test_unfinished_plan_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. D1, AC7."""
    stock()
    make_plan(capsys, "p1")
    before = plan_files("p1")
    error = call(capsys, "task", "delete", "p1", "--yes", code=1)
    assert error["code"] == "task_unfinished"
    assert call(capsys, "task", "show", "p1")["id"] == "p1"
    assert plan_files("p1") == before
    assert Path(".orca-planner/pins/quick@1/p1").is_file()


def test_force_deletes_an_unfinished_plan(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. D2, AC7."""
    stock()
    make_plan(capsys, "p1")
    result = call(capsys, "task", "delete", "p1", "--force", "--yes")
    assert (result["pins"], result["runs"]) == (1, 0)
    assert is_unknown(capsys, "p1")
    assert not Path(".orca-planner/pins/quick@1/p1").exists()


def test_dry_run_still_applies_the_refusals(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. I2, AC7: refusals come before the confirmation."""
    stock()
    make_plan(capsys, "p1")
    error = call(capsys, "task", "delete", "p1", code=1)
    assert error["code"] == "task_unfinished"


# ------------------------------------------------------------------------------------- E1, E2


def compile_plan_of_two(capsys: pytest.CaptureFixture[str]) -> None:
    """Plan `svc` with tasks `api` (producer) and `backend` (consumer)."""
    root = Path(".orca-planner")
    write_definition(root, "steps", "make-contract", PRODUCER_STEP)
    write_definition(root, "steps", "use-contract", CONSUMER_STEP)
    for workflow, (node, step) in PLAN_WORKFLOWS.items():
        write_definition(
            root,
            "workflows",
            workflow,
            f"id: {workflow}\nversion: 1\nstatus: draft\ndescription: {workflow}.\n"
            f"diagram: |\n  flowchart TD\n    {node}[{node}]\nnodes:\n  {node}: {{uses: {step}@1}}\n",
        )
    Path("requests").mkdir()
    Path("requests/api.md").write_text("Build api.")
    Path("requests/backend.md").write_text("Build backend.")
    Path("svc.yaml").write_text(
        "version: 1\nid: svc\nhitl: false\ntasks:\n"
        "  api:\n    request: requests/api.md\n    workflow: producer@1\n"
        "  backend:\n    request: requests/backend.md\n    workflow: consumer@1\n"
        "links:\n  - from: api\n    to: backend\n    outputs: [contract]\n"
    )
    call(capsys, "plan", "compile", "svc.yaml", "--yes")


def test_task_in_a_plan_is_refused_naming_it(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. E1, AC7."""
    compile_plan_of_two(capsys)
    error = call(capsys, "task", "delete", "api", "--yes", code=1)
    assert error["code"] == "task_in_plan"
    assert "svc" in error["message"]
    assert call(capsys, "task", "show", "api")["id"] == "api"


def test_force_does_not_override_a_plan(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. E2, AC7: the task is finished and still refused, with and without --force."""
    compile_plan_of_two(capsys)
    finish_plan(capsys, "api")
    for flags in ((), ("--force",)):
        error = call(capsys, "task", "delete", "api", *flags, "--yes", code=1)
        assert error["code"] == "task_in_plan"
        assert "svc" in error["message"]
    assert call(capsys, "task", "show", "api")["id"] == "api"


# --------------------------------------------------------------------------------------- F


def test_the_active_backend_holds_nothing_of_the_plan(
    capsys: pytest.CaptureFixture[str], backend: str
) -> None:
    """Kind: new. F, AC5: the stored rows or folders of the plan are gone, the other's are kept.

    The `backend` fixture runs this on both; the sqlite branch reads the tables directly,
    including `plan_tasks` (no row for the task may remain).
    """
    stock()
    for plan_id in ("p1", "p2"):
        make_plan(capsys, plan_id)
        finish_plan(capsys, plan_id)
    call(capsys, "task", "delete", "p1", "--yes")
    assert not Path(".orca-planner/tasks/p1").exists()
    assert Path(".orca-planner/tasks/p2").is_dir()
    if backend == "file":
        assert Path(".orca-planner/tasks/p2/task.json").is_file()
        return
    with sqlite3.connect(".orca-planner/plans.sqlite3") as conn:
        for table, column in (("tasks", "id"), ("events", "task_id"), ("plan_tasks", "task_id")):
            rows = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {column} = ?", ("p1",))
            assert rows.fetchone() == (0,), table
        assert conn.execute("SELECT COUNT(*) FROM tasks WHERE id = 'p2'").fetchone() == (1,)
        assert conn.execute("SELECT COUNT(*) FROM events WHERE task_id = 'p2'").fetchone()[0] > 0


# --------------------------------------------------------------------------- H1, H2, H3, H3b


def test_unknown_task(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. H1, AC3."""
    error = call(capsys, "task", "delete", "nope", "--yes", code=1)
    assert error["code"] == "unknown_task"
    assert not Path(".orca-planner").exists()


def test_repeating_a_delete_is_safe(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. H2, AC3."""
    stock()
    for plan_id in ("p1", "p2"):
        make_plan(capsys, plan_id)
        finish_plan(capsys, plan_id)
    other = plan_files("p2")
    call(capsys, "task", "delete", "p1", "--yes")
    assert call(capsys, "task", "delete", "p1", "--yes", code=1)["code"] == "unknown_task"
    assert plan_files("p2") == other
    assert call(capsys, "task", "show", "p2")["id"] == "p2"


def test_interrupted_delete_can_be_repeated(
    capsys: pytest.CaptureFixture[str],
    backend: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kind: new. H3, AC3: the plan record goes last, so a repeat finishes the job.

    The first call fails when the repository removes the plan; the second reports what it
    removed itself: no pins, runs or evidence are left to count.
    """
    finished_plan(capsys)
    repository = repository_type(backend, tmp_path)
    original: Callable[..., Any] | None = getattr(repository, "delete_task", None)
    failures: list[str] = []

    async def delete_once(self: object, plan_id: str) -> None:
        if not failures:
            failures.append(plan_id)
            raise RuntimeError("interrupted")
        assert original is not None
        await original(self, plan_id)

    monkeypatch.setattr(repository, "delete_task", delete_once, raising=False)
    assert call(capsys, "task", "delete", "p1", "--yes", code=1)
    assert failures == ["p1"]
    assert call(capsys, "task", "show", "p1")["id"] == "p1"
    assert own_records(Path(".orca-planner"), "p1") == []
    assert not Path(".orca-planner/tasks/p1/evidence").exists()

    result = call(capsys, "task", "delete", "p1", "--yes")
    assert result == {
        "task_id": "p1",
        "evidence_files": 0,
        "pins": 0,
        "runs": 0,
        "outcome": "deleted",
    }
    assert is_unknown(capsys, "p1")
    assert not Path(".orca-planner/tasks/p1").exists()


def test_failed_folder_removal_leaves_a_plan_the_repeat_finishes(
    capsys: pytest.CaptureFixture[str], backend: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kind: new. H3b, file backend: `shutil.rmtree` fails once; no `events.jsonl` survives."""
    if backend != "file":
        pytest.skip("the folder removal belongs to the file backend")
    finished_plan(capsys)
    real = shutil.rmtree
    attempts: list[str] = []

    def rmtree_once(path: Any, *args: Any, **kwargs: Any) -> None:
        if not attempts:
            attempts.append(str(path))
            raise OSError("disk error")
        real(path, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", rmtree_once)
    assert call(capsys, "task", "delete", "p1", "--yes", code=1)
    assert attempts
    assert Path(".orca-planner/tasks/p1/task.json").is_file()

    call(capsys, "task", "delete", "p1", "--yes")
    assert is_unknown(capsys, "p1")
    assert not list(Path(".orca-planner/tasks").rglob("events.jsonl"))
    assert not Path(".orca-planner/tasks/p1").exists()


# --------------------------------------------------------------------------------------- I1


def test_dry_run_lists_and_changes_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. I1, AC7."""
    finished_plan(capsys)
    before = store_files()
    shown = call(capsys, "task", "show", "p1")
    error = call(capsys, "task", "delete", "p1", code=2)
    assert error["code"] == "confirmation_required"
    metadata = error["metadata"]
    assert metadata["task_id"] == "p1"
    assert metadata["evidence_files"] >= 1
    assert (metadata["pins"], metadata["runs"]) == (1, 1)
    assert store_files() == before
    assert call(capsys, "task", "show", "p1") == shown


def test_dry_run_never_reaches_a_mutating_port(
    capsys: pytest.CaptureFixture[str],
    backend: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kind: new. A-7: without --yes the release, discard and delete ports are not called."""
    finished_plan(capsys)
    repository = repository_type(backend, tmp_path)
    called: list[str] = []
    armed: list[str] = []

    def forbid(name: str) -> Callable[..., None]:
        def refuse(*args: Any, **kwargs: Any) -> None:
            called.append(name)
            raise AssertionError(f"{name} must not run in a dry run")

        return refuse

    async def refuse_delete(self: object, task_id: str) -> None:
        called.append("delete")
        raise AssertionError("delete must not run in a dry run")

    build = CliState.build

    def build_and_arm(self: CliState, *args: Any, **kwargs: Any) -> Any:
        handlers = build(self, *args, **kwargs)
        handler = getattr(handlers, "delete_task", None)
        if handler is not None:
            monkeypatch.setattr(type(handler.catalog), "release", forbid("release"), raising=False)
            monkeypatch.setattr(type(handler.archive), "discard", forbid("discard"), raising=False)
            monkeypatch.setattr(repository, "delete_task", refuse_delete, raising=False)
            armed.extend(["release", "discard", "delete"])
        return handlers

    monkeypatch.setattr(CliState, "build", build_and_arm)
    before = store_files()
    error = call(capsys, "task", "delete", "p1", code=2)
    assert error["code"] == "confirmation_required"
    assert armed == ["release", "discard", "delete"]
    assert called == []
    assert store_files() == before


# ------------------------------------------------------------------------------------- J, K, L


def test_manual_plan_has_no_records(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. J, AC6."""
    make_plan(capsys, "m", workflow=None)
    result = call(capsys, "task", "delete", "m", "--force", "--yes")
    assert (result["pins"], result["runs"]) == (0, 0)
    assert is_unknown(capsys, "m")


def test_workflow_can_be_deleted_afterwards(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. K, AC2: no --force once the only plan using the version is gone."""
    finished_plan(capsys)
    assert call(capsys, "workflow", "delete", "quick@1", "--yes", code=1)["code"] == "in_use"
    call(capsys, "task", "delete", "p1", "--yes")
    assert call(capsys, "workflow", "delete", "quick@1", "--yes")["versions"] == [1]


def test_nested_workflow_pins_are_released(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. L, AC1, AC6: the plan pins the outer workflow and the one it uses."""
    root = Path(".orca-planner")
    write_definition(root, "steps", "one-step", STEP)
    write_definition(root, "workflows", "inner", INNER)
    write_definition(root, "workflows", "outer", OUTER)
    make_plan(capsys, "p1", "outer@1")
    finish_plan(capsys, "p1")
    assert Path(".orca-planner/pins/outer@1/p1").is_file()
    assert Path(".orca-planner/pins/inner@1/p1").is_file()
    result = call(capsys, "task", "delete", "p1", "--yes")
    assert result["pins"] == 2
    assert not Path(".orca-planner/pins/outer@1/p1").exists()
    assert not Path(".orca-planner/pins/inner@1/p1").exists()
    assert own_records(root, "p1") == []


# --------------------------------------------------------------------------------------- M, N


def test_memory_is_kept(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. M: the conclusion a plan left in memory is out of scope."""
    finished_plan(capsys)
    memory = Path(".orca-planner/memory")
    memory.mkdir()
    (memory / "p1.md").write_text("---\nplan: p1\n---\n## Decisions\n- kept\n")
    (memory / "index.jsonl").write_text('{"plan": "p1"}\n')
    before = {p.name: p.read_bytes() for p in memory.iterdir()}
    call(capsys, "task", "delete", "p1", "--yes")
    assert is_unknown(capsys, "p1")
    assert {p.name: p.read_bytes() for p in memory.iterdir()} == before


def test_ids_cannot_escape_the_store(capsys: pytest.CaptureFixture[str]) -> None:
    """Kind: new. N: an ID with `..` never reaches a path.

    The design lists this as a guard, but it cannot pass before the command exists
    (the command is unknown, exit 2), so it is a new test.
    """
    finished_plan(capsys)
    outside = Path(".orca-planner/x/keep.txt")
    outside.parent.mkdir()
    outside.write_text("keep")
    sibling = Path("x")
    sibling.mkdir()
    (sibling / "keep.txt").write_text("keep")
    before = store_files()
    error = call(capsys, "task", "delete", "../x", "--yes", code=1)
    assert error["code"] == "unknown_task"
    assert outside.read_text() == "keep"
    assert (sibling / "keep.txt").read_text() == "keep"
    assert store_files() == before
