"""`PlanDeletion.check`: the refusals of `plan delete`, in order (P4, contract 2 and 5).

Order: (1) a claimed step, always; (2) unless forced and only when the plan has tasks, finished
or unfinished work; (3) unless forced, a coordinator workspace. States with history are built
through the CLI and loaded from the store; an empty plan is built by hand. Both backends.
"""

import importlib
from pathlib import Path
from typing import Any

import pytest
from plan_cli_support import (
    claim_step,
    finish_task,
    load_plan,
    make_plan,
    populated,
)
from plan_cli_support import project as project  # noqa: F401  (fixture)


def errors() -> Any:
    return importlib.import_module("orca_planner.exceptions.planning_errors")


def check(
    plan: Any, tasks: dict[str, Any], *, workspace: str | None = None, force: bool = False
) -> None:
    module = importlib.import_module(
        "orca_planner.bounded_context.planning.domain.services.plan_deletion"
    )
    module.PlanDeletion.check(plan, tasks, workspace=workspace, force=force)


# -------------------------------------------------------------------------- 1: a claimed step


@pytest.mark.parametrize(("force", "workspace"), [(False, None), (True, None), (True, "wt_abc")])
def test_a_claimed_step_is_refused_whatever_the_flags(
    capsys: pytest.CaptureFixture[str],
    project: Path,
    backend: str,
    force: bool,
    workspace: str | None,
) -> None:
    """Kind: new. P4. `PlanStepActive(plan_id, task_id, step_id)`, even with `force` and a
    workspace, and before the finished and unfinished checks."""
    make_plan(capsys, "p", {"a": "one", "b": "one"})
    claim_step(capsys, "a", "one")
    plan, tasks = load_plan(backend, "p")
    with pytest.raises(errors().PlanStepActive) as caught:
        check(plan, tasks, workspace=workspace, force=force)
    assert caught.value.__error_code__ == "plan_step_active"
    assert caught.value.metadata == {"plan_id": "p", "task_id": "a", "step_id": "one"}


def test_the_first_claimed_step_in_task_order_is_named(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. P4. Tasks are scanned in plan order, then steps in step order."""
    make_plan(capsys, "p", {"first": "one", "second": "one"})
    claim_step(capsys, "second", "one")
    claim_step(capsys, "first", "one")
    plan, tasks = load_plan(backend, "p")
    with pytest.raises(errors().PlanStepActive) as caught:
        check(plan, tasks, force=True)
    assert caught.value.metadata["task_id"] == "first"


# -------------------------------------------------------------- 2: finished and unfinished work


def test_unfinished_work_is_refused_unless_forced(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. P4. `PlanUnfinished` (code `plan_unfinished`); `force` lets it pass."""
    populated(capsys, "p", finished=False)
    plan, tasks = load_plan(backend, "p")
    with pytest.raises(errors().PlanUnfinished) as caught:
        check(plan, tasks)
    assert caught.value.__error_code__ == "plan_unfinished"
    assert caught.value.metadata["plan_id"] == "p"
    check(plan, tasks, force=True)


def test_finished_work_is_refused_unless_forced(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. P4. `PlanFinished` (code `plan_finished`); `force` lets it pass."""
    populated(capsys, "p")
    plan, tasks = load_plan(backend, "p")
    with pytest.raises(errors().PlanFinished) as caught:
        check(plan, tasks)
    assert caught.value.__error_code__ == "plan_finished"
    assert caught.value.metadata["plan_id"] == "p"
    check(plan, tasks, force=True)


def test_members_missing_after_an_interrupted_delete_are_left_out(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. P4. A member absent from `tasks` does not count: with the only present task
    finished the plan is finished; with none present there is nothing to refuse."""
    populated(capsys, "p")
    plan, tasks = load_plan(backend, "p")
    with pytest.raises(errors().PlanFinished):
        check(plan, {"pa": tasks["pa"]})
    check(plan, {})


# --------------------------------------------------------------------------- 3: the workspace


def test_a_bound_empty_plan_is_refused_unless_forced(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. P4. No tasks: neither finished nor unfinished, so only the workspace refuses:
    `PlanBoundToWorkspace(plan_id, workspace)` with code `plan_bound`."""
    make_plan(capsys, "e")
    plan, tasks = load_plan(backend, "e")
    assert tasks == {}
    check(plan, {})
    with pytest.raises(errors().PlanBoundToWorkspace) as caught:
        check(plan, {}, workspace="wt_abc")
    assert caught.value.__error_code__ == "plan_bound"
    assert caught.value.metadata == {"plan_id": "e", "workspace": "wt_abc"}
    check(plan, {}, workspace="wt_abc", force=True)


def test_work_is_refused_before_the_workspace(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. P4. Finished or unfinished work answers first; with `force` a bound plan
    passes the last rung."""
    populated(capsys, "p", finished=False)
    plan, tasks = load_plan(backend, "p")
    with pytest.raises(errors().PlanUnfinished):
        check(plan, tasks, workspace="wt_abc")
    finish_task(capsys, "pb")
    plan, tasks = load_plan(backend, "p")
    with pytest.raises(errors().PlanFinished):
        check(plan, tasks, workspace="wt_abc")
    check(plan, tasks, workspace="wt_abc", force=True)
