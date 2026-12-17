"""`task edit`: change request, workflow or parameters of a task before any work starts (AC5).

Covers T15 to T21 and T22b. Driven through the CLI with `--json` on both storage backends.
Setup uses only existing commands; each test asserts its preconditions first.
"""

from pathlib import Path
from typing import Any

import pytest
from plan_cli_support import (
    STORE,
    call,
    catalog_type,
    claim_step,
    compile_plan,
    fail_once,
    finish_task,
    make_orphan,
    make_plan,
    snapshot,
    write_request,
)
from plan_cli_support import project as project  # noqa: F401  (fixture)

NEW_REQUEST = "Build a differently."


def editable(capsys: pytest.CaptureFixture[str]) -> None:
    """Open plan `p`: task `a` (workflow `one`, request `Build a.`) and `b` which takes
    `a.done_out`. Nothing started. `r2.md` holds a new request."""
    make_plan(capsys, "p", {"a": "one", "b": "takes-done"}, takes={"b": "a:done_out"})
    write_request("r2.md", NEW_REQUEST)
    shown = call(capsys, "task", "show", "a")
    assert (shown["request"], shown["workflow"]) == ("Build a.", "one@1")
    assert call(capsys, "plan", "show", "p")["order"] == ["a", "b"]


def events_of(capsys: pytest.CaptureFixture[str], task: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = call(capsys, "task", "events", task)["events"]
    return events


def pin_exists(ref: str, task: str) -> bool:
    return (STORE / "pins" / ref / task).is_file()


# ------------------------------------------------------------------------ T15: what it changes


def test_request_is_replaced_in_place(capsys: pytest.CaptureFixture[str], project: Path) -> None:
    """Kind: new. T15a, T19 (guard half). `--request FILE` changes the request; id, plan, links
    and steps stay. The task is `sealed` (built from a workflow) yet editable: the guard is the
    plan, not `Task.sealed`. An `edited` event is logged."""
    editable(capsys)
    before_plan = call(capsys, "plan", "show", "p")
    before_task = call(capsys, "task", "show", "a")
    assert before_task["sealed"] is True

    result = call(capsys, "task", "edit", "a", "--request", "r2.md", "--yes")

    assert result == {"id": "a", "plan_id": "p", "outcome": "edited", "workflow": "one@1"}
    after = call(capsys, "task", "show", "a")
    assert (after["id"], after["plan_id"], after["request"]) == ("a", "p", NEW_REQUEST)
    assert after["steps"] == before_task["steps"]
    assert call(capsys, "plan", "show", "p")["links"] == before_plan["links"]
    last = events_of(capsys, "a")[-1]
    assert last["kind"] == "edited"
    assert last["detail"]["request"] == "changed"


def test_workflow_is_repinned_and_the_old_pin_released(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T15b. `--workflow W@V` rebuilds the task on the new workflow: new pin held,
    old pin released, link `a -> b` intact, request kept."""
    editable(capsys)
    assert pin_exists("one@1", "a") and not pin_exists("two-out@1", "a")
    links = call(capsys, "plan", "show", "p")["links"]

    result = call(capsys, "task", "edit", "a", "--workflow", "two-out@1", "--yes")

    assert result == {"id": "a", "plan_id": "p", "outcome": "edited", "workflow": "two-out@1"}
    shown = call(capsys, "task", "show", "a")
    assert (shown["workflow"], shown["request"]) == ("two-out@1", "Build a.")
    spec = shown["steps"]["one"]["spec"]
    assert (spec["step_definition"], spec["outputs"]) == ("two-step@1", ["done_out", "extra_out"])
    assert pin_exists("two-out@1", "a") and not pin_exists("one@1", "a")
    assert call(capsys, "workflow", "show", "one@1")["pinned_by"] == []
    assert call(capsys, "plan", "show", "p")["links"] == links
    last = events_of(capsys, "a")[-1]
    assert (last["kind"], last["detail"]["workflow"], last["detail"]["request"]) == (
        "edited", "two-out@1", "kept",
    )  # fmt: skip


def test_a_bare_workflow_name_means_its_latest_version(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T15b (bare name). `--workflow two-out` resolves to `two-out@1`."""
    editable(capsys)
    result = call(capsys, "task", "edit", "a", "--workflow", "two-out", "--yes")
    assert (result["outcome"], result["workflow"]) == ("edited", "two-out@1")


def flagged_task(capsys: pytest.CaptureFixture[str], *options: str) -> None:
    """Task `f` in plan `q` (no human) on the `flagged` workflow, whose decision is settled by
    the `deep` parameter; `r2.md` holds a new request."""
    make_plan(capsys, "q")
    call(
        capsys, "task", "create", "f", write_request("f.md", "Build f."), "--workflow",
        "flagged@1", "--plan", "q", *options, "--yes",
    )  # fmt: skip
    write_request("r2.md", NEW_REQUEST)


def test_params_recompile_the_task(capsys: pytest.CaptureFixture[str], project: Path) -> None:
    """Kind: new. T15c. `--param` (repeated) re-evaluates the workflow: the decision a rule
    settles changes branch; id, plan and request stay."""
    flagged_task(capsys)
    before = call(capsys, "task", "show", "f")
    assert before["params"] == {"deep": "false", "mode": "fast"}
    assert before["gates"]["pick"]["resolution"] == "shallow"

    result = call(
        capsys, "task", "edit", "f", "--param", "deep=true", "--param", "mode=slow", "--yes"
    )

    assert (result["outcome"], result["plan_id"], result["workflow"]) == (
        "edited",
        "q",
        "flagged@1",
    )
    after = call(capsys, "task", "show", "f")
    assert after["params"] == {"deep": "true", "mode": "slow"}
    assert after["gates"]["pick"]["resolution"] == "deep"
    assert (after["steps"]["lhs"]["status"], after["steps"]["rhs"]["status"]) == (
        "skipped", "pending",
    )  # fmt: skip
    assert (after["id"], after["request"]) == ("f", "Build f.")
    assert pin_exists("flagged@1", "f")


def test_params_carry_over_unless_the_workflow_is_given(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T15c, Q-007. `--param` alone overlays the current parameters; with
    `--workflow` only the parameters of the command apply (the rest are defaults)."""
    flagged_task(capsys, "--param", "deep=true")
    assert call(capsys, "task", "show", "f")["params"] == {"deep": "true", "mode": "fast"}

    call(capsys, "task", "edit", "f", "--param", "mode=slow", "--yes")
    assert call(capsys, "task", "show", "f")["params"] == {"deep": "true", "mode": "slow"}

    call(capsys, "task", "edit", "f", "--workflow", "flagged@1", "--param", "mode=slow", "--yes")
    assert call(capsys, "task", "show", "f")["params"] == {"deep": "false", "mode": "slow"}


def test_a_task_without_a_workflow_can_take_one(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T15d, O4. A hand-made task with nothing started can be given a workflow."""
    make_plan(capsys, "p", {"m": None})
    before = call(capsys, "task", "show", "m")
    assert (before["workflow"], before["steps"]) == (None, {})

    result = call(capsys, "task", "edit", "m", "--workflow", "one", "--yes")

    assert (result["outcome"], result["workflow"]) == ("edited", "one@1")
    shown = call(capsys, "task", "show", "m")
    assert (shown["workflow"], list(shown["steps"])) == ("one@1", ["one"])
    assert pin_exists("one@1", "m")


# ------------------------------------------------------------------ T15e, T15f: usage and consent


def test_edit_without_an_option_is_a_usage_error(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T15e. None of `--request`, `--workflow`, `--param`: `invalid_usage`, exit 2,
    and the message names the options (an unknown command is also `invalid_usage`)."""
    editable(capsys)
    before = snapshot()
    error = call(capsys, "task", "edit", "a", "--yes", code=2)
    assert error["code"] == "invalid_usage"
    assert "--request" in error["message"] and "--workflow" in error["message"]
    assert snapshot() == before


def test_edit_without_yes_asks_to_confirm(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T15f. No `--yes`: `confirmation_required`, exit 2, the task is unchanged."""
    editable(capsys)
    before = snapshot()
    error = call(capsys, "task", "edit", "a", "--request", "r2.md", code=2)
    assert error["code"] == "confirmation_required"
    assert call(capsys, "task", "show", "a")["request"] == "Build a."
    assert snapshot() == before


# --------------------------------------------------------------------- T16 to T18: started tasks


def test_a_claimed_step_means_started(capsys: pytest.CaptureFixture[str], project: Path) -> None:
    """Kind: new. T16. `task_started` with a reason naming the claim and the step."""
    editable(capsys)
    claim_step(capsys, "a", "one")
    before = snapshot()
    error = call(capsys, "task", "edit", "a", "--request", "r2.md", "--yes", code=1)
    assert error["code"] == "task_started"
    assert "claim" in error["message"] and "one" in error["message"]
    assert error["metadata"]["task_id"] == "a"
    assert "claim" in error["metadata"]["reason"]
    assert snapshot() == before


def test_evidence_means_started(capsys: pytest.CaptureFixture[str], project: Path) -> None:
    """Kind: new. T17. A completed step has evidence, which takes precedence over its claim in
    the reason: `evidence on step 'one'`."""
    editable(capsys)
    finish_task(capsys, "a")
    before = snapshot()
    error = call(capsys, "task", "edit", "a", "--request", "r2.md", "--yes", code=1)
    assert error["code"] == "task_started"
    assert "evidence" in error["message"] and "one" in error["message"]
    assert error["metadata"]["reason"].startswith("evidence")
    assert snapshot() == before


def test_a_failed_claim_still_means_started(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T16 (contract 2). Any attempt counts, including a failed one."""
    editable(capsys)
    claim_step(capsys, "a", "one")
    call(capsys, "step", "fail", "a", "one", "c-1", "boom", "--yes")
    error = call(capsys, "task", "edit", "a", "--request", "r2.md", "--yes", code=1)
    assert error["code"] == "task_started"
    assert "claim" in error["metadata"]["reason"]


def test_a_decision_a_person_resolved_means_started(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T18. Resolving a decision before any claim also starts the task."""
    make_plan(capsys, "h", {"d": "choose"}, hitl=True)
    write_request("r2.md", NEW_REQUEST)
    call(capsys, "decision", "resolve", "d", "pick", "left", "--yes")
    shown = call(capsys, "task", "show", "d")
    assert shown["gates"]["pick"]["resolution"] == "left"
    assert all(s["attempts"] == [] for s in shown["steps"].values())
    before = snapshot()
    error = call(capsys, "task", "edit", "d", "--request", "r2.md", "--yes", code=1)
    assert error["code"] == "task_started"
    assert "decision" in error["message"] and "pick" in error["message"]
    assert snapshot() == before


def test_a_decision_settled_by_rule_is_not_started(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T18, Q-006. A gate the workflow settled by rule at creation is not work."""
    flagged_task(capsys)
    assert call(capsys, "task", "show", "f")["gates"]["pick"]["resolution"] == "shallow"
    result = call(capsys, "task", "edit", "f", "--request", "r2.md", "--yes")
    assert result["outcome"] == "edited"
    assert call(capsys, "task", "show", "f")["request"] == NEW_REQUEST


# -------------------------------------------------------------------------- T19: sealed plans


def test_a_task_of_a_compiled_plan_cannot_be_edited(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T19. `plan_sealed` with the contract message and the recovery next step."""
    compile_plan(capsys, "c", {"ct": "one"})
    write_request("r2.md", NEW_REQUEST)
    assert call(capsys, "plan", "show", "c")["open"] is False
    before = snapshot()
    error = call(capsys, "task", "edit", "ct", "--request", "r2.md", "--yes", code=1)
    assert error["code"] == "plan_sealed"
    assert "edit the plan file and compile a new plan" in error["message"]
    assert "'c'" in error["message"] and "'ct'" in error["message"]
    assert any("plan delete c --force --yes" in step for step in error["next_steps"])
    assert snapshot() == before


def test_sealed_is_reported_before_started(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T19 (order). A started task of a compiled plan is still `plan_sealed`."""
    compile_plan(capsys, "c", {"ct": "one"})
    write_request("r2.md", NEW_REQUEST)
    finish_task(capsys, "ct")
    error = call(capsys, "task", "edit", "ct", "--request", "r2.md", "--yes", code=1)
    assert error["code"] == "plan_sealed"


# ---------------------------------------------------------------------------- T20: unchanged


@pytest.mark.parametrize(
    ("flag_args"),
    [
        pytest.param(("--request", "same.md"), id="request"),
        pytest.param(("--workflow", "one@1"), id="workflow"),
        pytest.param(("--workflow", "one"), id="bare-workflow"),
    ],
)
def test_the_same_values_change_nothing(
    capsys: pytest.CaptureFixture[str], project: Path, flag_args: tuple[str, ...]
) -> None:
    """Kind: new. T20. Same request text, same workflow or same parameters: `unchanged`,
    exit 0, and the store is byte-equal (no event, no pin churn)."""
    editable(capsys)
    write_request("same.md", "Build a.")
    before = snapshot()
    result = call(capsys, "task", "edit", "a", *flag_args, "--yes")
    assert result == {"id": "a", "plan_id": "p", "outcome": "unchanged", "workflow": "one@1"}
    assert snapshot() == before


def test_the_same_params_change_nothing(capsys: pytest.CaptureFixture[str], project: Path) -> None:
    """Kind: new. T20 (`--param`). A parameter equal to the current one is `unchanged`."""
    flagged_task(capsys)
    before = snapshot()
    result = call(capsys, "task", "edit", "f", "--param", "deep=false", "--yes")
    assert result["outcome"] == "unchanged"
    assert snapshot() == before


def test_one_new_value_among_the_same_ones_is_an_edit(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T20 (mixed). Same request but a new workflow is `edited`."""
    editable(capsys)
    write_request("same.md", "Build a.")
    result = call(
        capsys, "task", "edit", "a", "--request", "same.md", "--workflow", "two-out", "--yes"
    )
    assert (result["outcome"], result["workflow"]) == ("edited", "two-out@1")


# ------------------------------------------------------------------------ T21: invalid edits


def test_a_workflow_missing_a_linked_output_is_refused(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. T21. `a.extra_out -> web` needs `two-out`; moving `a` to `one` would break
    the link: `invalid_plan` names the output and the producer task, nothing changes."""
    make_plan(capsys, "p", {"api": "two-out", "web": "takes-extra"}, takes={"web": "api:extra_out"})
    assert call(capsys, "plan", "show", "p")["links"][0]["outputs"] == ["extra_out"]
    before = snapshot()

    error = call(capsys, "task", "edit", "api", "--workflow", "one@1", "--yes", code=1)

    assert error["code"] == "invalid_plan"
    issues = error["metadata"]["errors"]
    assert issues and "extra_out" in str(issues) and "api" in str(issues)
    assert snapshot() == before
    assert pin_exists("two-out@1", "api") and not pin_exists("one@1", "api")


def test_params_without_any_workflow_are_refused(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. Contract 4. `--param` on a task with no workflow and none given: `invalid_plan`."""
    make_plan(capsys, "p", {"m": None})
    before = snapshot()
    error = call(capsys, "task", "edit", "m", "--param", "deep=true", "--yes", code=1)
    assert error["code"] == "invalid_plan"
    assert error["metadata"]["errors"]
    assert snapshot() == before


def test_unknown_task_is_refused(capsys: pytest.CaptureFixture[str], project: Path) -> None:
    """Kind: new. Contract 4. An unknown task, in a store with plans and in none at all."""
    write_request("r2.md", NEW_REQUEST)
    assert call(capsys, "task", "edit", "ghost", "--request", "r2.md", "--yes", code=1)["code"] == (
        "unknown_task"
    )
    make_plan(capsys, "p", {"a": "one"})
    before = snapshot()
    assert call(capsys, "task", "edit", "ghost", "--request", "r2.md", "--yes", code=1)["code"] == (
        "unknown_task"
    )
    assert snapshot() == before


def test_a_task_without_a_plan_is_refused_as_unknown_plan(
    capsys: pytest.CaptureFixture[str], project: Path
) -> None:
    """Kind: new. Contract 4. An orphan task (its plan record is gone) is `unknown_plan`."""
    make_orphan(capsys, "lost")
    write_request("r2.md", NEW_REQUEST)
    before = snapshot()
    error = call(capsys, "task", "edit", "lost", "--request", "r2.md", "--yes", code=1)
    assert error["code"] == "unknown_plan"
    assert snapshot() == before


# ----------------------------------------------------------------- T22b: a failed release reruns


@pytest.mark.parametrize(
    "after", [pytest.param(False, id="release-fails"), pytest.param(True, id="commit-fails")]
)
def test_a_rerun_after_a_failed_edit_finishes_it(
    capsys: pytest.CaptureFixture[str],
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    after: bool,
) -> None:
    """Kind: new. T22b, Q-002. The new pin is held before the save and the old one released
    last. Either the release fails (`release-fails`) or the commit fails once the old pin is
    already gone (`commit-fails`: the documented residual state). The record is rolled back
    either way, and the same edit run again converges: new pin held, old released."""
    editable(capsys)
    found = catalog_type(monkeypatch)
    call(capsys, "task", "list")
    failures = fail_once(monkeypatch, found[0], "release", after=after)
    task_before = call(capsys, "task", "show", "a")
    events_before = events_of(capsys, "a")

    first = call(capsys, "task", "edit", "a", "--workflow", "two-out@1", "--yes", code=1)
    assert failures() != [], first

    assert call(capsys, "task", "show", "a") == task_before
    assert events_of(capsys, "a") == events_before
    assert pin_exists("two-out@1", "a")
    assert pin_exists("one@1", "a") is not after

    result = call(capsys, "task", "edit", "a", "--workflow", "two-out@1", "--yes")
    assert result["outcome"] == "edited"
    assert call(capsys, "task", "show", "a")["workflow"] == "two-out@1"
    assert pin_exists("two-out@1", "a") and not pin_exists("one@1", "a")
    assert call(capsys, "workflow", "show", "one@1")["pinned_by"] == []
