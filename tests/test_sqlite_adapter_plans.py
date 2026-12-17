"""The sqlite planning adapters: plan summaries, `plan_id` on task reads and `delete_plan` (I1, I2).

The check bodies live in `plan_adapter_checks`; this module pins the backend and adds what is
specific to the sqlite layout.
"""

import asyncio
from pathlib import Path

import plan_adapter_checks as checks
import pytest
from plan_cli_support import populated, sqlite_count
from plan_cli_support import project as project  # noqa: F401  (fixture)

BACKEND = "sqlite"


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


def test_delete_plan_removes_its_rows_including_plan_tasks(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. I2. `delete_task` leaves `plan_tasks` rows, so `delete_plan` must remove
    the plan row and every `plan_tasks` row of the plan; the other plan keeps both."""
    populated(capsys, "p")
    populated(capsys, "q")
    assert sqlite_count("SELECT COUNT(*) FROM plan_tasks WHERE plan_id = ?", "p") == 2
    asyncio.run(checks.delete_members_and_plan(BACKEND, "p", ("pa", "pb")))
    assert sqlite_count("SELECT COUNT(*) FROM plans WHERE id = ?", "p") == 0
    assert sqlite_count("SELECT COUNT(*) FROM plan_tasks WHERE plan_id = ?", "p") == 0
    assert sqlite_count("SELECT COUNT(*) FROM plans WHERE id = ?", "q") == 1
    assert sqlite_count("SELECT COUNT(*) FROM plan_tasks WHERE plan_id = ?", "q") == 2
