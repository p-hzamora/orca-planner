"""Domain rules behind `task edit` (P3): `Task.started_reason`, `ensure_unstarted`, `rebuild`
and the `edited` event of `transitions`.

Tasks that need a claim, evidence or a decision are built through the CLI and loaded from the
store; hand-built `Task`s cover the rules that need no history. Runs on both backends.
"""

import importlib
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
from plan_cli_support import (
    call,
    claim_step,
    finish_task,
    load_task,
    make_plan,
    write_request,
)
from plan_cli_support import project as project  # noqa: F401  (fixture)

from orca_planner.bounded_context.planning.domain.entities.step import StepSpec
from orca_planner.bounded_context.planning.domain.entities.task import Task


def errors() -> Any:
    """The error module, imported when a test runs so a missing class fails that test only."""
    return importlib.import_module("orca_planner.exceptions.planning_errors")


def spec(key: str) -> StepSpec:
    return StepSpec(
        id=key,
        objective=f"Do {key}",
        instructions="Fixed prompt.",
        inputs=(),
        constraints=(),
        outputs=(f"{key}_out",),
        criteria=("done",),
    )


def built(
    task_id: str = "t",
    request: str = "Build t.",
    *,
    hitl: bool = False,
    steps: tuple[str, ...] = ("a",),
    seal: bool = True,
) -> Task:
    task = Task.create(task_id, request, hitl=hitl)
    for key in steps:
        task.put(spec(key))
    if seal:
        task.seal()
    return task


# ----------------------------------------------------------------------------- started_reason


def test_a_task_nobody_touched_is_unstarted(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. P3. No claim, evidence or decision: no reason, and `ensure_unstarted` is silent."""
    make_plan(capsys, "p", {"a": "one"})
    task = load_task(backend, "a")
    assert task.started_reason() is None
    assert task.ensure_unstarted() is None


def test_hand_made_steps_do_not_count_as_started() -> None:
    """Kind: new. P3, O4. Steps put by hand on a task with no workflow are not work done."""
    task = Task.create("m", "Build m.", hitl=False)
    task.put(spec("a"))
    task.put(spec("b"))
    assert task.started_reason() is None
    task.ensure_unstarted()


def test_a_claim_is_the_reason(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. P3. A claim without evidence: `claim on step 'one'`."""
    make_plan(capsys, "p", {"a": "one"})
    claim_step(capsys, "a", "one")
    assert load_task(backend, "a").started_reason() == "claim on step 'one'"


def test_a_failed_attempt_still_counts_as_a_claim(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. P3. Any attempt in any step counts, including a failed one."""
    make_plan(capsys, "p", {"a": "one"})
    claim_step(capsys, "a", "one")
    call(capsys, "step", "fail", "a", "one", "c-1", "boom", "--yes")
    assert load_task(backend, "a").started_reason() == "claim on step 'one'"


def test_evidence_beats_the_claim_in_the_reason(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. P3. Precedence: evidence, then claim, then decision."""
    make_plan(capsys, "p", {"a": "one"})
    finish_task(capsys, "a")
    assert load_task(backend, "a").started_reason() == "evidence on step 'one'"


def test_a_decision_a_person_resolved_is_the_reason(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. P3. A gate resolved by a person on a human-in-the-loop task."""
    make_plan(capsys, "h", {"d": "choose"}, hitl=True)
    assert load_task(backend, "d").started_reason() is None
    call(capsys, "decision", "resolve", "d", "pick", "left", "--yes")
    assert load_task(backend, "d").started_reason() == "decision 'pick' resolved"


def test_a_gate_settled_by_rule_is_not_started(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. P3, Q-006. A rule-decided gate in a task with no human is not work."""
    make_plan(capsys, "q", {"f": "flagged"})
    assert call(capsys, "task", "show", "f")["gates"]["pick"]["resolution"] == "shallow"
    assert load_task(backend, "f").started_reason() is None


def test_ensure_unstarted_raises_task_started_with_the_reason(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. P3. `TaskStarted(task_id, reason)` with code `task_started`."""
    make_plan(capsys, "p", {"a": "one"})
    claim_step(capsys, "a", "one")
    with pytest.raises(errors().TaskStarted) as caught:
        load_task(backend, "a").ensure_unstarted()
    assert caught.value.__error_code__ == "task_started"
    assert caught.value.metadata == {"task_id": "a", "reason": "claim on step 'one'"}


# --------------------------------------------------------------------------------- rebuild


def test_rebuild_with_the_same_inputs_changes_nothing() -> None:
    """Kind: new. P3. Equal request, workflow pin and imports: `False` and the task is intact."""
    task = built()
    before = deepcopy(task)
    assert task.rebuild(built()) is False
    assert task == before


def test_rebuild_replaces_request_and_steps_in_place() -> None:
    """Kind: new. P3. A different replacement: `True`; request and steps are the new ones and
    the task keeps its identity."""
    task = built(request="Build t.", steps=("a",))
    same_object = task
    assert task.rebuild(built(request="Build it again.", steps=("x", "y"))) is True
    assert task is same_object
    assert (task.id, task.request) == ("t", "Build it again.")
    assert set(task.steps) == {"x", "y"}
    assert task.sealed


def test_rebuild_accepts_an_empty_unsealed_replacement() -> None:
    """Kind: new. P3. A task with no workflow edited by request only: no steps, not sealed."""
    task = built(steps=(), seal=False)
    assert task.rebuild(built(request="Other.", steps=(), seal=False)) is True
    assert task.request == "Other."


@pytest.mark.parametrize(
    "replacement",
    [
        pytest.param(lambda: built(task_id="other"), id="another-id"),
        pytest.param(lambda: built(hitl=True), id="another-hitl"),
        pytest.param(lambda: built(seal=False), id="steps-not-sealed"),
    ],
)
def test_rebuild_refuses_a_replacement_that_is_not_the_same_task(replacement: object) -> None:
    """Kind: new. P3. Another id, another human-in-the-loop policy, or steps left unsealed:
    typed `WorkflowGate`, and the task is untouched."""
    task = built()
    before = deepcopy(task)
    with pytest.raises(errors().WorkflowGate):
        task.rebuild(replacement())  # type: ignore[operator]
    assert task == before


def test_rebuild_refuses_a_started_task(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. P3. `rebuild` re-runs `ensure_unstarted`: `TaskStarted`, task untouched."""
    make_plan(capsys, "p", {"a": "one"})
    claim_step(capsys, "a", "one")
    task = load_task(backend, "a")
    before = deepcopy(task)
    with pytest.raises(errors().TaskStarted):
        task.rebuild(built(task_id="a", request="Changed.", steps=("one",)))
    assert task == before


# ------------------------------------------------------------------------------ transitions


def edited(before: Task | None, after: Task) -> list[object]:
    from orca_planner.bounded_context.planning.domain.services.transitions import transitions

    return [e for e in transitions(before, after) if e.kind == "edited"]


def test_a_changed_request_logs_one_edited_event() -> None:
    """Kind: new. P3, D-014. `edited` with `request: changed`; no workflow pin: empty ref."""
    task = built()
    before = deepcopy(task)
    task.rebuild(built(request="Changed."))
    [event] = edited(before, task)
    assert event.detail == {"workflow": "", "request": "changed"}  # type: ignore[attr-defined]


def test_an_unchanged_task_logs_no_edited_event() -> None:
    """Kind: guard. P3. Nothing differs between before and after: no `edited` event."""
    task = built()
    assert edited(deepcopy(task), task) == []


def test_a_first_save_logs_no_edited_event() -> None:
    """Kind: guard. P3. With no `before` the task is new, not edited."""
    assert edited(None, built()) == []


def test_edit_events_of_a_stored_task_through_the_cli(
    capsys: pytest.CaptureFixture[str], project: Path, backend: str
) -> None:
    """Kind: new. P3. A stored task rebuilt with another request logs `edited` once."""
    make_plan(capsys, "p", {"a": "one"})
    write_request("r2.md", "Changed.")
    task = load_task(backend, "a")
    before = deepcopy(task)
    assert task.rebuild(built(task_id="a", request="Changed.", steps=("one",))) is True
    assert len(edited(before, task)) == 1
