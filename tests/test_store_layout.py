"""Store layout after the rename (AC10, contract 1.H): `plans/` holds plans, `tasks/` holds tasks.

No migration, no legacy fallback: an old store folder is never read.
"""

import json
import sqlite3
from pathlib import Path

import pytest
from rename_support import call, compile_service, complete_step, plan_file
from rename_support import file_store as file_store  # noqa: F401  (fixture)
from rename_support import isolated as isolated  # noqa: F401  (fixture)


def test_file_store_keeps_one_folder_per_task_and_one_per_plan(
    capsys: pytest.CaptureFixture[str], file_store: Path
) -> None:
    """Kind: new. AC4, AC10. `tasks/<id>/task.json` per node, `plans/<id>/plan.json` per plan."""
    compile_service(capsys)
    assert sorted(p.name for p in (file_store / "tasks").iterdir()) == [
        "api",
        "backend",
        "frontend",
    ]
    for task in ("api", "backend", "frontend"):
        assert json.loads((file_store / "tasks" / task / "task.json").read_text())["id"] == task
        assert (file_store / "tasks" / task / "events.jsonl").is_file()
    assert [p.name for p in (file_store / "plans").iterdir()] == ["svc"]
    stored = json.loads((file_store / "plans" / "svc" / "plan.json").read_text())
    assert stored["id"] == "svc"
    assert stored["tasks"] == ["api", "backend", "frontend"]
    assert not (file_store / "programs").exists()


def test_task_document_has_steps_not_tasks(
    capsys: pytest.CaptureFixture[str], file_store: Path
) -> None:
    """Kind: new. Contract 1.G. The stored task lists `steps`; the plan holds the task IDs."""
    compile_service(capsys)
    stored = json.loads((file_store / "tasks" / "api" / "task.json").read_text())
    assert set(stored["steps"]) == {"contract", "rest"}
    assert "tasks" not in stored


def test_events_are_logged_per_task_with_step_added(
    capsys: pytest.CaptureFixture[str], file_store: Path
) -> None:
    """Kind: new. Contract 1.A, 1.G. Event kind `step_added`; the log is keyed by `task_id`."""
    compile_service(capsys)
    lines = (file_store / "tasks" / "api" / "events.jsonl").read_text().splitlines()
    events = [json.loads(line) for line in lines]
    assert "step_added" in {e["kind"] for e in events}
    assert "task_added" not in {e["kind"] for e in events}


def test_evidence_lives_under_the_task_and_step(
    capsys: pytest.CaptureFixture[str], file_store: Path
) -> None:
    """Kind: new. Contract 1.H. `tasks/<task>/evidence/<step>/<assignment>/`."""
    compile_service(capsys)
    complete_step(capsys, "api", "contract", "c-1")
    folder = file_store / "tasks" / "api" / "evidence" / "contract" / "c-1"
    assert folder.is_dir()
    assert any(folder.rglob("*.md"))
    assert not (file_store / "plans" / "api").exists()


def test_a_folder_of_the_old_layout_is_not_read(
    capsys: pytest.CaptureFixture[str], file_store: Path
) -> None:
    """Kind: new. AC10. Leftover `plans/old/plan.json` is not a task: no fallback to the old layout."""
    (file_store / "plans" / "old").mkdir(parents=True)
    (file_store / "plans" / "old" / "plan.json").write_text("{}")
    assert call(capsys, "task", "show", "old", code=1)["code"] == "unknown_task"


def test_sqlite_store_has_tasks_plans_and_plan_tasks_tables(
    capsys: pytest.CaptureFixture[str], isolated: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Kind: new. AC10, contract 1.H. Tables `tasks`, `plans`, `plan_tasks` (task_id unique), `events`."""
    monkeypatch.setenv("ORCA_PLANNER_BACKEND", "sqlite")
    compile_service(capsys)
    with sqlite3.connect(isolated / ".orca-planner" / "plans.sqlite3") as db:
        tables = {r[0] for r in db.execute("select name from sqlite_master where type = 'table'")}
        assert {"tasks", "plans", "plan_tasks", "events"} <= tables
        assert not {"programs", "program_plans"} & tables
        columns = {r[1] for r in db.execute("pragma table_info(plan_tasks)")}
        assert {"plan_id", "task_id"} <= columns
        unique = [r for r in db.execute("pragma index_list(plan_tasks)") if r[2]]
        assert unique, "task_id must be UNIQUE"
        assert db.execute("select count(*) from plan_tasks").fetchone()[0] == 3


def test_task_ids_are_unique_across_plans(
    capsys: pytest.CaptureFixture[str], isolated: Path
) -> None:
    """Kind: new. D-001. A task ID already in one plan cannot be compiled into another."""
    call(capsys, "plan", "compile", plan_file("one", {"a": "standalone"}), "--yes")
    other = plan_file("two", {"a": "standalone"}, name="two.yaml")
    error = call(capsys, "plan", "compile", other, "--yes", code=1)
    # Compile validates the whole file first: the clash is an `invalid_plan` issue naming the owner.
    assert error["code"] == "invalid_plan"
    assert "already belongs to plan 'one'" in error["metadata"]["errors"][0]["message"]
    assert call(capsys, "plan", "show", "two", code=1)["code"] == "unknown_plan"
