"""`plan list`: every plan with its progress, read only (AC3, Req 2, T3 to T5 and T22c)."""

from pathlib import Path
from typing import Any

import pytest
from plan_cli_support import (
    call,
    compile_plan,
    finish_task,
    make_plan,
    populated,
    snapshot,
)
from plan_cli_support import project as project  # noqa: F401  (fixture)
from rename_support import text_of


def three_plans(capsys: pytest.CaptureFixture[str]) -> None:
    """`open1` (2 tasks, 1 finished), `hitl1` (--hitl, 1 task, none finished), `sealed1`
    (compiled, 3 tasks, all finished)."""
    make_plan(capsys, "open1", {"o1": "one", "o2": "one"})
    finish_task(capsys, "o1")
    make_plan(capsys, "hitl1", {"h1": "one"}, hitl=True)
    compile_plan(capsys, "sealed1", {"s1": "one", "s2": "one", "s3": "one"})
    for task in ("s1", "s2", "s3"):
        finish_task(capsys, task)


def test_plan_list_json_lists_every_plan_with_all_fields(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T3a. One entry per plan, ordered by `plan_id`, with the exact five keys."""
    three_plans(capsys)
    assert call(capsys, "plan", "list") == {
        "plans": [
            {"plan_id": "hitl1", "open": True, "hitl": True, "task_count": 1, "finished_count": 0},
            {"plan_id": "open1", "open": True, "hitl": False, "task_count": 2, "finished_count": 1},
            {
                "plan_id": "sealed1",
                "open": False,
                "hitl": False,
                "task_count": 3,
                "finished_count": 3,
            },
        ]  # fmt: skip
    }


def test_plan_list_text_has_one_line_per_plan(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T3b. Id, open or sealed, task and finished counts, with the right plural."""
    three_plans(capsys)
    lines = {line.split()[0]: line for line in text_of(capsys, "plan", "list").splitlines() if line}
    assert set(lines) == {"hitl1", "open1", "sealed1"}
    assert "2 tasks" in lines["open1"] and "1 finished" in lines["open1"]
    assert "open" in lines["open1"] and "sealed" not in lines["open1"]
    assert "sealed" in lines["sealed1"] and "open" not in lines["sealed1"]
    assert "1 task" in lines["hitl1"] and "1 tasks" not in lines["hitl1"]
    assert "3 tasks" in lines["sealed1"] and "3 finished" in lines["sealed1"]


def test_plan_list_on_an_empty_store_is_empty_and_writes_nothing(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T4. No plans: `{"plans": []}`, exit 0, a no-plans line in text, never
    `unknown_plan`, and no plan store is created."""
    before = snapshot()
    assert call(capsys, "plan", "list") == {"plans": []}
    assert "no plans" in text_of(capsys, "plan", "list").lower()
    assert snapshot() == before


def test_a_plan_is_open_until_it_is_compiled(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T5. Created plans stay open and keep growing; a compiled plan is sealed
    and refuses new tasks."""
    make_plan(capsys, "grown", {"g1": "one"})
    compile_plan(capsys, "fixed", {"c1": "one"})
    plans: dict[str, dict[str, Any]] = {
        p["plan_id"]: p for p in call(capsys, "plan", "list")["plans"]
    }
    assert (plans["grown"]["open"], plans["fixed"]["open"]) == (True, False)
    call(
        capsys, "task", "create", "g2", "requests/g1.md", "--workflow", "one@1",
        "--plan", "grown", "--yes",
    )  # fmt: skip
    refused = call(
        capsys, "task", "create", "c2", "requests/g1.md", "--workflow", "one@1",
        "--plan", "fixed", "--yes", code=1,
    )  # fmt: skip
    assert refused["code"] == "plan_sealed"
    plans = {p["plan_id"]: p for p in call(capsys, "plan", "list")["plans"]}
    assert (plans["grown"]["open"], plans["grown"]["task_count"]) == (True, 2)
    assert (plans["fixed"]["open"], plans["fixed"]["task_count"]) == (False, 1)


def test_plan_list_writes_nothing(capsys: pytest.CaptureFixture[str], project: Path) -> None:
    """Kind: new. T22c. The store (records, events, evidence, pins, runs) is the same after."""
    populated(capsys, "p")
    three_plans(capsys)
    before = snapshot()
    assert len(call(capsys, "plan", "list")["plans"]) == 4
    text_of(capsys, "plan", "list")
    assert snapshot() == before
