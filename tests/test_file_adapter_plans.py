"""The file planning adapters: plan summaries, `plan_id` on task reads and `delete_plan` (I1, I2).

The check bodies live in `plan_adapter_checks`; this module pins the backend and adds what is
specific to the file layout.
"""

import asyncio
from pathlib import Path

import plan_adapter_checks as checks
import pytest
from plan_cli_support import STORE, populated
from plan_cli_support import project as project  # noqa: F401  (fixture)

BACKEND = "file"


@pytest.fixture(autouse=True)
def backend(monkeypatch: pytest.MonkeyPatch) -> str:
    """These tests are about one backend: override the suite-wide backend matrix."""
    monkeypatch.setenv("ORCA_PLANNER_BACKEND", BACKEND)
    return BACKEND


def test_plan_summaries_of_a_missing_store(tmp_path: Path) -> None:
    """Kind: new. I1/I2. `plan_summaries()` is `()` when the store is absent and stays absent."""
    checks.plan_summaries_of_a_store_that_does_not_exist(BACKEND, tmp_path)


def test_plan_summaries_are_ordered_by_plan_id(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. I1/I2. One `PlanSummaryDto` per plan with open, hitl and the counts."""
    checks.plan_summaries_are_ordered_by_plan_id(capsys, BACKEND)


def test_task_reads_fill_the_plan_id(capsys: pytest.CaptureFixture[str], project: Path) -> None:
    """Kind: new. I1/I2, Q-003. `show` and `summaries` carry the plan; an orphan has `None`."""
    checks.show_and_summaries_fill_the_plan_id(capsys, BACKEND)


def test_delete_plan_removes_only_that_plan(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. I1/I2. Plan record, ownership and summary entry are gone after the commit."""
    checks.delete_plan_removes_only_that_plan(capsys, BACKEND)


def test_delete_plan_waits_for_the_commit(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. I1/I2. Read-your-writes inside the unit of work, rollback when it fails."""
    checks.delete_plan_is_seen_at_once_and_kept_back_until_commit(capsys, BACKEND)


def test_delete_plan_removes_the_plan_folder_and_keeps_the_others(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. I1. `plans/p` is removed (record, then folder); `plans/q` stays."""
    populated(capsys, "p")
    populated(capsys, "q")
    assert (STORE / "plans" / "p" / "plan.json").is_file()
    asyncio.run(checks.delete_members_and_plan(BACKEND, "p", ("pa", "pb")))
    assert not (STORE / "plans" / "p").exists()
    assert (STORE / "plans" / "q" / "plan.json").is_file()
    assert not (STORE / "tasks" / "pa").exists()
