"""`plan delete`: removes a plan with its tasks, links, evidence, pins and run records (AC4).

Covers T6 to T14 and T22a: dry run, `--yes`, every refusal in its order, `--force`, the
coordinator receipt, the `task_in_plan` pointer and the commit-failure rerun. Driven through
the CLI with `--json` on both storage backends. Error data is read from `error["metadata"]`.
"""

import shutil
from pathlib import Path
from typing import Any

import pytest
from plan_cli_support import (
    STORE,
    bind_receipt,
    call,
    claim_step,
    drop_task,
    evidence_files,
    expected_counts,
    fail_once,
    finish_task,
    make_plan,
    owned_files,
    pin_files,
    populated,
    receipt_files,
    repository_type,
    snapshot,
    sqlite_count,
)
from plan_cli_support import project as project  # noqa: F401  (fixture)

TASKS = ("pa", "pb")


def is_gone(capsys: pytest.CaptureFixture[str], plan_id: str, tasks: tuple[str, ...]) -> None:
    """The plan and each of its tasks are unknown, and no file of them is left."""
    assert call(capsys, "plan", "show", plan_id, code=1)["code"] == "unknown_plan"
    listed = {e["id"] for e in call(capsys, "task", "list")["tasks"]}
    for task in tasks:
        assert call(capsys, "task", "show", task, code=1)["code"] == "unknown_task"
        assert call(capsys, "task", "events", task, code=1)["code"] == "unknown_task"
        assert task not in listed
        assert owned_files(task) == {}
        assert not (STORE / "tasks" / task).exists()


# ------------------------------------------------------------------------- T6, T7: the dry run


def test_dry_run_lists_the_removal_and_changes_nothing(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T6. Without `--yes`: exit 2, `confirmation_required`, the counts, no change."""
    populated(capsys, "p")
    counts = expected_counts(capsys, "p", TASKS)
    assert counts["tasks"] == 2 and counts["links"] == 1
    assert counts["evidence_files"] >= 2 and counts["pins"] >= 2 and counts["runs"] >= 2
    before = snapshot()
    error = call(capsys, "plan", "delete", "p", "--force", code=2)
    assert error["code"] == "confirmation_required"
    assert error["metadata"] == counts
    assert snapshot() == before
    assert call(capsys, "plan", "show", "p")["order"] == list(TASKS)


def test_yes_removes_exactly_what_the_dry_run_listed(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T7. The applied counts equal the dry-run counts; the plan, its tasks, events,
    evidence, pins and runs are gone; another plan is untouched."""
    populated(capsys, "p")
    make_plan(capsys, "q", {"qa": "two-out"})
    finish_task(capsys, "qa")
    other_before = owned_files("qa")
    other_show = call(capsys, "task", "show", "qa")
    other_plan = call(capsys, "plan", "show", "q")
    dry = call(capsys, "plan", "delete", "p", "--force", code=2)["metadata"]

    result = call(capsys, "plan", "delete", "p", "--force", "--yes")

    assert result["outcome"] == "deleted"
    assert result == {**dry, "outcome": "deleted"}
    is_gone(capsys, "p", TASKS)
    assert call(capsys, "workflow", "show", "one@1")["pinned_by"] == []
    assert call(capsys, "workflow", "show", "takes-done@1")["pinned_by"] == []
    assert call(capsys, "workflow", "delete", "one@1", "--yes")["versions"] == [1]
    assert owned_files("qa") == other_before
    assert call(capsys, "task", "show", "qa") == other_show
    assert call(capsys, "plan", "show", "q") == other_plan
    assert call(capsys, "workflow", "show", "two-out@1")["pinned_by"] == ["task:qa"]


def test_the_backend_holds_nothing_of_the_deleted_plan(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. T7 (store rows). No `plans`, `plan_tasks`, `tasks` or `events` row of the plan
    stays in SQLite, and no plan folder in the file store; the other plan is kept."""
    populated(capsys, "p")
    populated(capsys, "q")
    call(capsys, "plan", "delete", "p", "--force", "--yes")
    if backend == "file":
        assert not (STORE / "plans" / "p").exists()
        assert (STORE / "plans" / "q" / "plan.json").is_file()
        return
    assert sqlite_count("SELECT COUNT(*) FROM plans WHERE id = ?", "p") == 0
    assert sqlite_count("SELECT COUNT(*) FROM plan_tasks WHERE plan_id = ?", "p") == 0
    for task in TASKS:
        assert sqlite_count("SELECT COUNT(*) FROM tasks WHERE id = ?", task) == 0
        assert sqlite_count("SELECT COUNT(*) FROM events WHERE task_id = ?", task) == 0
    assert sqlite_count("SELECT COUNT(*) FROM plans WHERE id = ?", "q") == 1
    assert sqlite_count("SELECT COUNT(*) FROM plan_tasks WHERE plan_id = ?", "q") == 2


# ---------------------------------------------------------------------------- T8: unknown plan


@pytest.mark.parametrize("flags", [(), ("--yes",), ("--force", "--yes")])
def test_unknown_plan_is_refused_before_anything_else(
    capsys: pytest.CaptureFixture[str], project: Path, flags: tuple[str, ...]
) -> None:
    """Kind: new. T8. `unknown_plan` (exit 1, not 2), with or without `--yes`; nothing changes."""
    populated(capsys, "p")
    before = snapshot()
    assert call(capsys, "plan", "delete", "nope", *flags, code=1)["code"] == "unknown_plan"
    assert snapshot() == before


def test_unknown_plan_on_a_store_that_does_not_exist(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T8. No store at all is `unknown_plan` too, and none is created."""
    before = snapshot()
    assert call(capsys, "plan", "delete", "nope", "--yes", code=1)["code"] == "unknown_plan"
    assert snapshot() == before


# --------------------------------------------------------------------- T9: unsettled step


@pytest.mark.parametrize("flags", [(), ("--force",)])
def test_a_claimed_step_is_refused_even_with_force(
    capsys: pytest.CaptureFixture[str], project: Path, flags: tuple[str, ...]
) -> None:
    """Kind: new. T9. `plan_step_active` names the task and the step; `--force` does not apply."""
    make_plan(capsys, "p", {"a": "one"})
    claim_step(capsys, "a", "one")
    before = snapshot()
    error = call(capsys, "plan", "delete", "p", *flags, "--yes", code=1)
    assert error["code"] == "plan_step_active"
    assert error["metadata"] == {"plan_id": "p", "task_id": "a", "step_id": "one"}
    assert "a" in error["message"] and "one" in error["message"]
    assert snapshot() == before


def test_a_settled_step_no_longer_blocks_the_delete(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T9 (after `step fail`). The same delete now needs `--force` (unfinished)."""
    make_plan(capsys, "p", {"a": "one"})
    claim_step(capsys, "a", "one")
    assert call(capsys, "plan", "delete", "p", "--force", "--yes", code=1)["code"] == (
        "plan_step_active"
    )
    call(capsys, "step", "fail", "a", "one", "c-1", "boom", "--yes")
    assert call(capsys, "plan", "delete", "p", "--yes", code=1)["code"] == "plan_unfinished"
    call(capsys, "plan", "delete", "p", "--force", "--yes")
    is_gone(capsys, "p", ("a",))


def test_the_first_claimed_step_in_task_order_is_named(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T9 (order). Tasks are checked in plan order."""
    make_plan(capsys, "p", {"first": "one", "second": "one"})
    claim_step(capsys, "second", "one")
    claim_step(capsys, "first", "one")
    error = call(capsys, "plan", "delete", "p", "--force", "--yes", code=1)
    assert error["metadata"]["task_id"] == "first"


# ------------------------------------------------------ T10, T13: unfinished and finished work


def test_unfinished_plan_is_refused_without_force(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T10a. `plan_unfinished`, next steps mention `--force`, nothing changes."""
    populated(capsys, "p", finished=False)
    before = snapshot()
    error = call(capsys, "plan", "delete", "p", "--yes", code=1)
    assert error["code"] == "plan_unfinished"
    assert error["metadata"]["plan_id"] == "p"
    assert "tasks" in error["metadata"]
    assert any("--force" in step for step in error["next_steps"])
    assert snapshot() == before


def test_force_deletes_an_unfinished_plan(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T10b. `--force --yes` removes the plan and both tasks."""
    populated(capsys, "p", finished=False)
    result = call(capsys, "plan", "delete", "p", "--force", "--yes")
    assert (result["plan_id"], result["tasks"], result["outcome"]) == ("p", 2, "deleted")
    is_gone(capsys, "p", TASKS)


def test_finished_work_needs_force(capsys: pytest.CaptureFixture[str], project: Path) -> None:
    """Kind: new. T13. A finished plan is history: `plan_finished`, then `--force` deletes it."""
    populated(capsys, "p")
    before = snapshot()
    error = call(capsys, "plan", "delete", "p", "--yes", code=1)
    assert error["code"] == "plan_finished"
    assert any("--force" in step for step in error["next_steps"])
    assert snapshot() == before
    call(capsys, "plan", "delete", "p", "--force", "--yes")
    is_gone(capsys, "p", TASKS)


# ------------------------------------------------------------------------ T11: bound plans


def test_empty_bound_plan_is_refused_as_bound(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T11 (coordinator resolution). An empty plan is neither finished nor unfinished,
    so only the workspace blocks it: `plan_bound`, receipt kept, nothing changed."""
    make_plan(capsys, "e")
    bind_receipt(capsys, "e", "wt_abc")
    before = snapshot()
    error = call(capsys, "plan", "delete", "e", "--yes", code=1)
    assert error["code"] == "plan_bound"
    assert error["metadata"] == {"plan_id": "e", "workspace": "wt_abc"}
    assert any("--force" in step for step in error["next_steps"])
    assert len(receipt_files("e")) == 1
    assert snapshot() == before


def test_force_deletes_a_bound_plan_and_its_receipt(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T11b. The dry run lists the receipt and keeps it; `--force --yes` removes it."""
    make_plan(capsys, "e")
    bind_receipt(capsys, "e")
    dry = call(capsys, "plan", "delete", "e", "--force", code=2)
    assert dry["code"] == "confirmation_required"
    assert dry["metadata"]["receipt"] is True
    assert len(receipt_files("e")) == 1
    result = call(capsys, "plan", "delete", "e", "--force", "--yes")
    assert (result["receipt"], result["outcome"]) == (True, "deleted")
    assert receipt_files("e") == []
    assert call(capsys, "plan", "show", "e", code=1)["code"] == "unknown_plan"


def test_force_deletes_a_finished_bound_plan_and_its_receipt(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T11b. Tasks and receipt of a finished bound plan go with one `--force --yes`;
    without `--force` the finished rung answers first (`plan_finished`), receipt kept."""
    populated(capsys, "p")
    bind_receipt(capsys, "p")
    assert call(capsys, "plan", "delete", "p", "--yes", code=1)["code"] == "plan_finished"
    assert len(receipt_files("p")) == 1
    result = call(capsys, "plan", "delete", "p", "--force", "--yes")
    assert (result["tasks"], result["receipt"]) == (2, True)
    assert receipt_files("p") == []
    is_gone(capsys, "p", TASKS)


def test_another_plans_receipt_is_kept(capsys: pytest.CaptureFixture[str], project: Path) -> None:
    """Kind: new. T11b. Only the deleted plan's receipt is removed."""
    make_plan(capsys, "e")
    make_plan(capsys, "f")
    bind_receipt(capsys, "e", "wt_e")
    bind_receipt(capsys, "f", "wt_f")
    call(capsys, "plan", "delete", "e", "--force", "--yes")
    assert receipt_files("e") == [] and len(receipt_files("f")) == 1
    assert call(capsys, "plan", "show", "f")["id"] == "f"


# --------------------------------------------------------------------- T12: refusal order


def test_refusals_come_in_the_stated_order(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T12. One plan that fails every check at once is refused rung by rung:
    unknown, step active (even with --force), unfinished, finished, then (with --force) the
    dry run lists the receipt. A refused plan never reaches the dry run (O3)."""
    make_plan(capsys, "p", {"a": "one", "b": "one"})
    claim_step(capsys, "a", "one")
    bind_receipt(capsys, "p")

    def refused(*args: str, code: int = 1) -> str:
        before = snapshot()
        error = call(capsys, "plan", "delete", *args, code=code)
        assert snapshot() == before
        return str(error["code"])

    assert refused("ghost") == "unknown_plan"
    assert refused("p", "--force") == "plan_step_active"
    assert refused("p") == "plan_step_active"
    call(capsys, "step", "fail", "a", "one", "c-1", "boom", "--yes")
    assert refused("p") == "plan_unfinished"
    call(capsys, "step", "retry", "a", "one", "c-1", "--yes")
    finish_task(capsys, "a")
    finish_task(capsys, "b")
    assert refused("p") == "plan_finished"
    assert refused("p", "--force", code=2) == "confirmation_required"
    assert len(receipt_files("p")) == 1


# ------------------------------------------------------------------- T14: task delete pointer


def test_task_delete_still_refuses_a_task_in_a_plan(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: guard. T14a. `task delete` of a member is `task_in_plan` and the task stays."""
    make_plan(capsys, "p", {"a": "one"})
    error = call(capsys, "task", "delete", "a", "--yes", code=1)
    assert error["code"] == "task_in_plan"
    assert call(capsys, "task", "show", "a")["id"] == "a"


def test_task_in_plan_names_plan_delete(capsys: pytest.CaptureFixture[str], project: Path) -> None:
    """Kind: new. T14b. Message and next steps point at `plan delete p`."""
    make_plan(capsys, "p", {"a": "one"})
    error = call(capsys, "task", "delete", "a", "--yes", code=1)
    assert error["code"] == "task_in_plan"
    assert "plan delete" in error["message"]
    assert any("plan delete p" in step for step in error["next_steps"])


# ---------------------------------------------------------------- T22a: a failed commit reruns


def test_a_rerun_after_a_failed_commit_finishes_the_job(
    capsys: pytest.CaptureFixture[str],
    project: Path,
    backend: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Kind: new. T22a, Q-002. Every effect has run (pins released, evidence discarded, receipt
    removed) when the commit fails at the plan record: records roll back and stay readable,
    and the same command run again converges; a third call finds nothing."""
    populated(capsys, "p")
    bind_receipt(capsys, "p")
    repository = repository_type(backend, tmp_path)
    failures = fail_once(monkeypatch, repository, "delete_plan", after=True)

    first = call(capsys, "plan", "delete", "p", "--force", "--yes", code=1)
    assert failures() == [("p",)], first

    assert call(capsys, "plan", "show", "p")["order"] == list(TASKS)
    assert [call(capsys, "task", "show", t)["id"] for t in TASKS] == list(TASKS)
    assert sum(pin_files(t) + evidence_files(t) for t in TASKS) == 0
    assert receipt_files("p") == []

    result = call(capsys, "plan", "delete", "p", "--force", "--yes")
    assert (result["outcome"], result["tasks"]) == ("deleted", 2)
    is_gone(capsys, "p", TASKS)
    assert call(capsys, "plan", "delete", "p", "--force", "--yes", code=1)["code"] == (
        "unknown_plan"
    )


def test_a_plan_left_half_deleted_says_how_to_finish(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. Contract 4. A crash can remove a member before the plan record: `plan show`
    then fails with `invalid_record` and the message says repeating
    `plan delete PLAN_ID --force --yes` finishes the job (which it does)."""
    populated(capsys, "p")
    # The handler removes pins, runs and evidence before the commit: a crash between the two
    # leaves a plan whose member record is gone and whose external files are already released.
    for leftover in owned_files("pb"):
        Path(leftover).unlink()
    shutil.rmtree(Path(".orca-planner/tasks/pb"), ignore_errors=True)
    drop_task(backend, "pb")

    error: dict[str, Any] = call(capsys, "plan", "show", "p", code=1)
    assert error["code"] == "invalid_record"
    assert "plan delete p --force --yes" in error["message"]
    result = call(capsys, "plan", "delete", "p", "--force", "--yes")
    assert (result["tasks"], result["outcome"]) == (1, "deleted")
    is_gone(capsys, "p", TASKS)
