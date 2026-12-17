"""`task show` and `task list` name the plan that owns each task (AC2, Req 1, T1 and T2).

An orphan task (the leftover of an interrupted create or compile: its plan record is gone)
has `plan_id: null`; `task show` and `task list` never raise for it (Q-003). Driven through
the CLI on both storage backends.
"""

from pathlib import Path
from typing import Any

import pytest
from plan_cli_support import call, make_orphan, make_plan
from plan_cli_support import project as project  # noqa: F401  (fixture)
from rename_support import text_of

SHOW_KEYS = {
    "id", "request", "hitl", "workflow", "params", "next_step", "outcome", "steps", "sealed",
    "ready", "gates", "warnings",
}  # fmt: skip
LIST_KEYS = {
    "id", "request", "hitl", "workflow", "next_step", "sealed", "statuses", "ready", "waiting",
}  # fmt: skip


def two_plans(capsys: pytest.CaptureFixture[str]) -> None:
    """`p1` holds t1 and t2; `p2` holds t3."""
    make_plan(capsys, "p1", {"t1": "one", "t2": "one"})
    make_plan(capsys, "p2", {"t3": "one"})


def test_task_show_json_carries_the_owning_plan(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T1a. `task show --json` has `plan_id` equal to the plan that holds the task."""
    two_plans(capsys)
    shown = {task: call(capsys, "task", "show", task) for task in ("t1", "t2", "t3")}
    assert {task: result["id"] for task, result in shown.items()} == {
        "t1": "t1", "t2": "t2", "t3": "t3",
    }  # fmt: skip
    assert {task: result.get("plan_id") for task, result in shown.items()} == {
        "t1": "p1", "t2": "p1", "t3": "p2",
    }  # fmt: skip


def test_task_show_text_names_the_plan_after_the_header(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T1b, Q-005. Text: the line `Plan: p1`, in the style of `Next step:`, right
    after the `Task ID (outcome)` header; the other plan is not mentioned."""
    two_plans(capsys)
    text = text_of(capsys, "task", "show", "t1")
    lines = text.splitlines()
    assert lines[0] == "Task t1 (current)"
    assert lines[1] == "Plan: p1"
    assert "p2" not in text


def test_task_show_json_keeps_every_existing_key(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: guard. T1c. Adding `plan_id` removes nothing and changes no existing value."""
    two_plans(capsys)
    shown = call(capsys, "task", "show", "t1")
    assert SHOW_KEYS <= set(shown)
    assert (shown["id"], shown["hitl"], shown["workflow"]) == ("t1", False, "one@1")
    assert shown["request"] == "Build t1."
    assert shown["sealed"] is True
    assert list(shown["steps"]) == ["one"]


def test_task_list_json_carries_the_plan_of_every_entry(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T2. Every entry of `task list --json` has `plan_id`."""
    two_plans(capsys)
    entries = call(capsys, "task", "list")["tasks"]
    assert {e["id"]: e.get("plan_id") for e in entries} == {"t1": "p1", "t2": "p1", "t3": "p2"}


def test_task_list_json_keeps_every_existing_key(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: guard. G3. Entries still have the keys and values they had before `plan_id`."""
    two_plans(capsys)
    entries = {e["id"]: e for e in call(capsys, "task", "list")["tasks"]}
    assert all(LIST_KEYS <= set(e) for e in entries.values())
    assert (entries["t1"]["workflow"], entries["t1"]["hitl"]) == ("one@1", False)
    assert entries["t1"]["statuses"] == {"pending": 1}
    assert entries["t1"]["ready"] == ["one"]


def test_task_list_on_an_empty_store_is_empty(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: guard. T2 (empty-store half). No store: `{"tasks": []}`, exit 0."""
    assert call(capsys, "task", "list") == {"tasks": []}


def test_task_list_text_names_the_plan_on_every_line(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T2 (text). Each line of `task list` names the plan of its task."""
    make_plan(capsys, "svc", {"t1": "one"})
    make_plan(capsys, "other", {"t3": "one"})
    lines = text_of(capsys, "task", "list").splitlines()
    by_task = {line.split()[0]: line for line in lines if line.strip()}
    assert "svc" in by_task["t1"] and "other" not in by_task["t1"]
    assert "other" in by_task["t3"] and "svc" not in by_task["t3"]


# ----------------------------------------------------------------------------- orphan tasks


def orphan_with_neighbour(capsys: pytest.CaptureFixture[str]) -> None:
    """Task `lost` lost its plan; `kept` still has plan `p1`."""
    make_plan(capsys, "p1", {"kept": "one"})
    make_orphan(capsys, "lost")


def test_orphan_task_show_has_a_null_plan_id(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T2 + Q-003. `task show` of an orphan succeeds with `plan_id: null`."""
    orphan_with_neighbour(capsys)
    shown = call(capsys, "task", "show", "lost")
    assert "plan_id" in shown
    assert shown["plan_id"] is None
    assert shown["id"] == "lost"


def test_orphan_task_does_not_break_task_list(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. Q-003. One orphan does not break `task list`: it is listed with a null plan."""
    orphan_with_neighbour(capsys)
    entries: list[dict[str, Any]] = call(capsys, "task", "list")["tasks"]
    plans = {e["id"]: e.get("plan_id", "<missing>") for e in entries}
    assert plans == {"kept": "p1", "lost": None}


def test_orphan_task_show_text_says_it_has_no_plan(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. Q-003. Text names no plan, says the task has none and how to adopt it."""
    orphan_with_neighbour(capsys)
    lowered = text_of(capsys, "task", "show", "lost").lower()
    assert "no plan" in lowered
    assert "create" in lowered


def test_rerunning_the_create_adopts_an_orphan(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. Q-003. The same `plan create` again gives the orphan its plan back."""
    make_orphan(capsys, "lost")
    assert call(capsys, "task", "show", "lost").get("plan_id", "<missing>") is None
    call(
        capsys, "plan", "create", "lost", "requests/lost.md", "--workflow", "one@1",
        "--no-hitl", "--yes",
    )  # fmt: skip
    assert call(capsys, "task", "show", "lost").get("plan_id") == "lost"
    assert call(capsys, "plan", "show", "lost")["order"] == ["lost"]
